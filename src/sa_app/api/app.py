import asyncio
import hmac
import json
import logging
import os
import tempfile
import time
import uuid
from contextlib import asynccontextmanager, contextmanager, suppress
from functools import partial
from pathlib import Path
from threading import RLock
from typing import Annotated, Any, Literal

from fastapi import (
    Body,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as StarletteUploadFile

from sa_app import __version__
from sa_app.config import ApplicationConfig, load_config
from sa_app.data_sources import (
    DataSourceRegistry,
)
from sa_app.orchestration.services import ApplicationServices, create_services
from sa_app.streaming.live_stream import TelephonyLiveStreamHandler, parse_stream_command
from sa_core.exceptions import (
    EnrollmentValidationError,
    InvalidAudioError,
    SpeakerRecognitionError,
)
from sa_core.utils.request_context import request_id_context

from .analysis import (
    ANALYSIS_METRICS,
    batch_worker_operation,
    resolve_batch_entries,
    validate_json_batch,
)
from .audit import emit_audit_event
from .exception_handlers import register_handlers
from .helpers import batch_upload_destination, temp_upload_file
from .inference_executor import (
    InferenceCrashError,
    InferenceRequest,
    InferenceTimeoutError,
)
from .jobs import JobHandle, JobManager
from .persistent_jobs import JobStore
from .playback import PlaybackStore
from .routers.enrollment import router as enrollment_router
from .routers.playback import router as playback_router
from .routers.sources import router as sources_router
from .routers.speakers import router as speakers_router
from .routers.stt import router as stt_router
from .routers.system import router as system_router
from .routers.ui import STATIC_DIR
from .routers.ui import router as ui_router
from .runtime import current_services, execute_request, request_lease, run_inference
from .runtime import with_playback as runtime_with_playback
from .serializers import processing_payload, serialize
from .workflows import analyze_data_source_file

logger = logging.getLogger("sa_app.api")


class ServiceState:
    def __init__(self, config: ApplicationConfig):
        self.config = config
        self.services: ApplicationServices | None = None
        self.error: str | None = None
        self._lock = RLock()
        self._active: dict[int, int] = {}
        self._retired: dict[int, ApplicationServices] = {}

    def get(self) -> ApplicationServices:
        with self._lock:
            if self.services is None:
                try:
                    self.services = create_services(self.config)
                    self.error = None
                except Exception as exc:
                    self.error = str(exc)
                    raise
            return self.services

    def apply(self, config: ApplicationConfig) -> ApplicationServices:
        model_changed = (
            self.config.embedding.provider,
            self.config.embedding.model,
        ) != (
            config.embedding.provider,
            config.embedding.model,
        )
        replacement = create_services(
            config,
            rebuild_search_index_on_mismatch=model_changed,
        )
        with self._lock:
            previous = self.services
            self.config = config
            self.services = replacement
            self.error = None
            if previous is not None:
                key = id(previous)
                if self._active.get(key, 0):
                    self._retired[key] = previous
                else:
                    previous.close()
        return replacement

    @contextmanager
    def lease(self):
        runtime = self.get()
        key = id(runtime)
        with self._lock:
            self._active[key] = self._active.get(key, 0) + 1
        try:
            yield runtime
        finally:
            with self._lock:
                remaining = self._active[key] - 1
                if remaining:
                    self._active[key] = remaining
                else:
                    self._active.pop(key, None)
                    retired = self._retired.pop(key, None)
                    if retired is not None:
                        retired.close()

    def close(self) -> None:
        with self._lock:
            if self.services:
                key = id(self.services)
                if self._active.get(key, 0):
                    self._retired[key] = self.services
                else:
                    self.services.close()
                self.services = None


def create_app(config: ApplicationConfig | None = None) -> FastAPI:
    selected = config or load_config()
    state = ServiceState(selected)
    data_sources = DataSourceRegistry(selected.paths.data_sources)
    job_store = JobStore(selected.paths.database.with_name("jobs.db"))
    job_manager = JobManager(job_store)
    playback = PlaybackStore(selected.api.playback_ttl_seconds)

    def ensure_allowed_data_path(path: str | Path) -> Path:
        from .helpers import ensure_allowed_data_path as _helpers_ensure

        return _helpers_ensure(path, state.config.api.allowed_data_roots)

    def with_playback(payload: dict[str, Any], path: Path) -> dict[str, Any]:
        return runtime_with_playback(playback, payload, path)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        playback.sweep()
        playback.close()
        state.close()

    application = FastAPI(title="SesAtlas", version=__version__, lifespan=lifespan)
    application.state.service_state = state
    application.state.job_manager = job_manager
    application.state.job_store = job_store
    application.state.data_sources = data_sources
    application.state.playback = playback
    if selected.api.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=selected.api.cors_origins,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    rate_limit_state: dict[str, list[float]] = {}
    rate_limit_lock = RLock()

    @application.middleware("http")
    async def rate_limit_middleware(request: Request, call_next):
        if request.method == "OPTIONS":
            return await call_next(request)
        limit = state.config.api.rate_limit_requests
        if limit <= 0:
            return await call_next(request)
        now = time.monotonic()
        window = state.config.api.rate_limit_window_seconds
        client = request.client.host if request.client else "unknown"
        with rate_limit_lock:
            timestamps = [item for item in rate_limit_state.get(client, []) if item > now - window]
            if len(timestamps) >= limit:
                retry_after = max(1, int(now - timestamps[0] + window))
                response = JSONResponse(
                    status_code=429,
                    content={"error": "RATE_LIMITED", "detail": "Too many requests"},
                    headers={"Retry-After": str(retry_after)},
                )
                return response
            timestamps.append(now)
            rate_limit_state[client] = timestamps
        return await call_next(request)

    @application.middleware("http")
    async def bearer_auth_middleware(request: Request, call_next):
        if not state.config.api.auth_required or request.url.path in {
            "/health",
            "/ready",
            "/openapi.json",
            "/docs",
        }:
            return await call_next(request)
        expected = os.environ.get(state.config.api.auth_token_env, "")
        authorization = request.headers.get("Authorization", "")
        supplied = authorization.removeprefix("Bearer ").strip()
        if not expected or not supplied or not hmac.compare_digest(supplied, expected):
            return JSONResponse(
                status_code=401,
                content={"error": "UNAUTHORIZED", "detail": "A valid bearer token is required"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)

    application.mount("/ui/assets", StaticFiles(directory=STATIC_DIR), name="ui_assets")
    application.include_router(ui_router)
    application.include_router(playback_router)
    application.include_router(system_router)
    application.include_router(speakers_router)
    application.include_router(sources_router)
    application.include_router(stt_router)
    application.include_router(enrollment_router)
    register_handlers(application)

    @application.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        started = time.perf_counter()
        token = request_id_context.set(request_id)
        holder: dict[str, Any] = {}
        runtime_token = request_lease.set(holder)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            logger.info(
                "request_complete request_id=%s method=%s path=%s status=%s",
                request_id,
                request.method,
                request.url.path,
                response.status_code,
            )
            emit_audit_event(
                event="http_request_complete",
                request_id=request_id,
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration_ms=(time.perf_counter() - started) * 1000,
            )
            return response
        finally:
            manager = holder.get("manager")
            if manager is not None:
                manager.__exit__(None, None, None)
            request_lease.reset(runtime_token)
            request_id_context.reset(token)

    def services() -> ApplicationServices:
        return current_services(state)

    def _execute_request(request: InferenceRequest) -> dict[str, Any]:
        """Run one analysis request through the configured (isolated) executor."""
        return execute_request(state, request)

    def _run_inference(request: InferenceRequest) -> dict[str, Any]:
        """Run one analysis request outside the API process when configured.

        Heavy native inference (sherpa-onnx / onnxruntime / ctranslate2) executes
        in a supervised child process by default so a segfault or CUDA abort can
        never take this API worker down mid-request. The single-slot JobManager
        also serializes analysis against bulk enrollment.
        """
        return run_inference(state, job_manager, request)

    def _run_analysis_batch(
        handle: JobHandle,
        entries: list[tuple[str, Path]],
        operation: str,
        *,
        speaker_id: str | None = None,
        metric: str | None = None,
    ) -> dict[str, Any]:
        """Run one operation over many audio files under a shared job handle.

        Entries are ``(label, path)`` pairs; the label is the file name/relative
        path shown in the UI. A per-file failure (invalid audio, worker crash or
        timeout, missing model) becomes an ``ERROR`` row instead of aborting the
        batch. A user stop surfaces as ``409 JOB_CANCELLED`` at the next
        :meth:`JobHandle.checkpoint`. The batch loop runs the executor directly
        so it can checkpoint between files instead of claiming the analysis slot
        once per file like :func:`_run_inference`.
        """
        results: list[dict[str, Any]] = []
        for label, path in entries:
            handle.checkpoint()
            item: dict[str, Any] = {"file": label, "path": str(path), "sourcePath": label}
            try:
                payload = _execute_request(
                    InferenceRequest(
                        operation=operation,
                        path=str(path),
                        metric=metric,
                        speaker_id=speaker_id,
                        filename=path.name,
                    )
                )
                item.update({"status": "COMPLETED", **payload})
            except (
                SpeakerRecognitionError,
                InferenceCrashError,
                InferenceTimeoutError,
                ValueError,
                OSError,
            ) as exc:
                handle.advance(current=label, error=True)
                item["status"] = "ERROR"
                item["error"] = str(exc)
            else:
                handle.advance(current=label)
            results.append(item)
        completed = sum(1 for item in results if item["status"] == "COMPLETED")
        return {
            "total": len(results),
            "completed": completed,
            "failed": len(results) - completed,
            "results": results,
        }

    def _begin_analysis_batch(entries: list[tuple[str, Path]]) -> JobHandle:
        return job_manager.begin(
            "analysis", len(entries), "Sesler analiz ediliyor…", phase="analyze", controllable=True
        )

    @application.post("/v1/data-sources/{source_id}/process")
    def process_data_source_audio(source_id: str, payload: Annotated[dict[str, Any], Body()]):
        handle = job_manager.begin(
            "analysis", 1, "Ses analizi çalışıyor…", phase="analyze", controllable=False
        )
        try:
            return analyze_data_source_file(
                services(),
                data_sources,
                state.config,
                source_id,
                str(payload.get("relativePath", "")),
                operation=str(payload.get("operation", "identify")),
                metric=str(payload.get("metric") or "") or None,
                speaker_id=str(payload.get("speakerId") or "").strip() or None,
                handle=handle,
            )
        except (KeyError, OSError, SpeakerRecognitionError, ValueError) as exc:
            handle.fail(str(exc))
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            handle.fail(str(exc))
            raise
        finally:
            job_manager.finish()

    def _run_json_batch(payload: dict[str, Any]) -> dict[str, Any]:
        """Run one JSON batch body (upload batches stay multipart).

        Shared by ``POST /v1/analysis/batch`` (JSON bodies), the legacy
        ``POST /v1/data-sources/{id}/process-batch`` and
        ``POST /v1/library/process`` aliases so every batch task resolves
        through the same validation, source resolution and worker operation.
        """
        operation, metric, speaker_id, all_metrics, source = validate_json_batch(payload)
        entries = resolve_batch_entries(
            source,
            payload["paths"],
            data_sources=data_sources,
            ensure_allowed_data_path=ensure_allowed_data_path,
            store_root=state.config.paths.enrollment.resolve(),
        )
        handle = _begin_analysis_batch(entries)
        try:
            return _run_analysis_batch(
                handle,
                entries,
                batch_worker_operation(operation, all_metrics),
                speaker_id=speaker_id,
                metric=metric,
            )
        finally:
            job_manager.finish()

    @application.post("/v1/data-sources/{source_id}/process-batch")
    def process_data_source_audio_batch(source_id: str, payload: Annotated[dict[str, Any], Body()]):
        return _run_json_batch({**payload, "source": {"type": "data-source", "id": source_id}})

    @application.post("/v1/library/process")
    def process_library_recordings(payload: Annotated[dict[str, Any], Body()]):
        return _run_json_batch({**payload, "source": {"type": "library"}})

    @application.post("/v1/analysis/batch")
    async def batch_analysis(request: Request):
        """Run one operation over many audio files.

        Multipart bodies upload the audio (the folder source kind). JSON bodies
        reference known paths in a registered data source or the enrollment
        audio store — the same contract as the legacy
        ``/v1/data-sources/{id}/process-batch`` and ``/v1/library/process``
        aliases, which both funnel through :func:`_run_json_batch`.
        """
        if request.headers.get("content-type", "").startswith("application/json"):
            try:
                payload = await request.json()
            except ValueError as exc:
                raise HTTPException(
                    status_code=422, detail="JSON body is required for JSON batch analysis"
                ) from exc
            return await run_in_threadpool(_run_json_batch, payload)
        form = await request.form()
        operation = str(form.get("operation", "identify"))
        all_metrics = str(form.get("all_metrics", "")).lower() in {"1", "true", "yes", "on"}
        batch_worker_operation(operation, all_metrics)
        raw_metric = form.get("metric")
        metric = raw_metric if isinstance(raw_metric, str) else None
        if metric not in ANALYSIS_METRICS:
            raise HTTPException(status_code=422, detail="Unsupported metric")
        audio_files = [
            item for item in form.getlist("audio_files") if isinstance(item, StarletteUploadFile)
        ]
        relative_paths = [str(item) for item in form.getlist("relative_paths")]
        raw_speaker_id = form.get("speaker_id")
        speaker_id = raw_speaker_id if isinstance(raw_speaker_id, str) else None
        if not audio_files:
            raise HTTPException(status_code=422, detail="At least one audio file is required")
        if len(audio_files) != len(relative_paths):
            raise EnrollmentValidationError(
                "audio_files and relative_paths must contain the same number of items"
            )
        if operation == "verify" and not str(speaker_id or "").strip():
            raise HTTPException(status_code=422, detail="speaker_id is required for verify")
        handle = job_manager.begin(
            "analysis",
            len(audio_files),
            "Yüklemeler hazırlanıyor…",
            phase="upload",
            controllable=True,
        )
        try:
            with tempfile.TemporaryDirectory(prefix="speaker-batch-analysis-") as temporary:
                upload_root = Path(temporary)
                entries: list[tuple[str, Path]] = []
                for index, (upload, relative_path) in enumerate(
                    zip(audio_files, relative_paths, strict=True), start=1
                ):
                    handle.update(done=index - 1, current=relative_path, phase="upload")
                    destination = batch_upload_destination(upload_root, relative_path)
                    payload = await upload.read(state.config.api.max_upload_bytes + 1)
                    if len(payload) > state.config.api.max_upload_bytes:
                        raise HTTPException(
                            status_code=413, detail="Uploaded audio exceeds max_upload_bytes"
                        )
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(payload)
                    entries.append((relative_path, destination))
                handle.update(done=len(audio_files), current="", phase="analyze")
                worker_operation = batch_worker_operation(operation, all_metrics)
                response = await run_in_threadpool(
                    _run_analysis_batch,
                    handle,
                    entries,
                    worker_operation,
                    speaker_id=speaker_id,
                    metric=metric,
                )
                if worker_operation == "process":
                    # Keep the uploaded tree sliceable so the detected-speaker
                    # save actions can enroll from it after the request ends.
                    response["retentionToken"] = playback.retain_tree(upload_root)
                return response
        finally:
            job_manager.finish()

    @application.get("/v1/jobs")
    def job_history(limit: Annotated[int, Query(ge=1, le=200)] = 50):
        return {"jobs": job_store.list(limit)}

    @application.get("/v1/jobs/active")
    def active_job():
        snapshot = job_manager.snapshot()
        return snapshot if snapshot is not None else {"active": False}

    @application.post("/v1/jobs/pause")
    def pause_job():
        snapshot = job_manager.snapshot()
        if snapshot is None:
            raise HTTPException(status_code=409, detail="No active job to pause")
        if not snapshot["controllable"]:
            raise HTTPException(status_code=409, detail="This job does not support controls")
        if snapshot["state"] != "running":
            raise HTTPException(status_code=409, detail=f"Cannot pause a {snapshot['state']} job")
        job_manager.pause()
        return job_manager.snapshot()

    @application.post("/v1/jobs/resume")
    def resume_job():
        snapshot = job_manager.snapshot()
        if snapshot is None:
            raise HTTPException(status_code=409, detail="No active job to resume")
        if not snapshot["controllable"]:
            raise HTTPException(status_code=409, detail="This job does not support controls")
        if snapshot["state"] != "paused":
            raise HTTPException(status_code=409, detail=f"Cannot resume a {snapshot['state']} job")
        job_manager.resume()
        return job_manager.snapshot()

    @application.post("/v1/jobs/stop")
    def stop_job():
        snapshot = job_manager.snapshot()
        if snapshot is None:
            raise HTTPException(status_code=409, detail="No active job to stop")
        if not snapshot["controllable"]:
            raise HTTPException(status_code=409, detail="This job does not support controls")
        job_manager.stop()
        return job_manager.snapshot()

    @application.get("/v1/jobs/{job_id}")
    def job_detail(job_id: str):
        snapshot = job_store.get(job_id)
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return snapshot

    @application.post("/v1/embed")
    async def embed(
        audio_file: Annotated[UploadFile, File()],
        include_embedding: Annotated[bool, Query()] = False,
    ):
        if include_embedding and not state.config.api.expose_embeddings:
            raise HTTPException(
                status_code=403, detail="Embedding responses are disabled by configuration"
            )
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            return await run_in_threadpool(
                _run_inference,
                InferenceRequest(
                    operation="embed",
                    path=str(path),
                    include_embedding=include_embedding,
                ),
            )

    @application.post("/v1/verify")
    async def verify(
        speaker_id: Annotated[str, Form()],
        audio_file: Annotated[UploadFile, File()],
        metric: Annotated[Literal["cosine", "l2", "hamming", "hybrid"] | None, Form()] = None,
    ):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            payload = await run_in_threadpool(
                _run_inference,
                InferenceRequest(
                    operation="verify",
                    path=str(path),
                    speaker_id=speaker_id,
                    metric=metric,
                ),
            )
            return with_playback(payload, path)

    @application.post("/v1/identify")
    async def identify(
        audio_file: Annotated[UploadFile, File()],
        metric: Annotated[Literal["cosine", "l2", "hamming", "hybrid"] | None, Form()] = None,
        all_metrics: Annotated[bool, Form()] = False,
    ):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            payload = await run_in_threadpool(
                _run_inference,
                InferenceRequest(
                    operation="identify_metrics" if all_metrics else "identify",
                    path=str(path),
                    metric=metric,
                ),
            )
            return with_playback(payload, path)

    @application.post("/v1/diarize")
    async def diarize(audio_file: Annotated[UploadFile, File()]):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            payload = await run_in_threadpool(
                _run_inference, InferenceRequest(operation="diarize", path=str(path))
            )
            return with_playback(payload, path)

    @application.post("/v1/process")
    async def process(
        audio_file: Annotated[UploadFile, File()],
        metric: Annotated[Literal["cosine", "l2", "hamming", "hybrid"] | None, Form()] = None,
    ):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            payload = await run_in_threadpool(
                _run_inference,
                InferenceRequest(operation="process", path=str(path), metric=metric),
            )
            return with_playback(payload, path)

    @application.post("/v1/emotion")
    async def analyze_emotion(audio_file: Annotated[UploadFile, File()]):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            payload = await run_in_threadpool(
                _run_inference, InferenceRequest(operation="emotion", path=str(path))
            )
            return with_playback(payload, path)

    @application.websocket("/v1/stream")
    async def live_stream(websocket: WebSocket, emotion: bool = False):
        await websocket.accept()
        handler = TelephonyLiveStreamHandler(state.config.audio.max_duration_seconds)
        emotion_active = emotion and state.config.emotion.enabled
        emotion_queue: asyncio.Queue[tuple[int, int, float, float, bytes]] = asyncio.Queue(
            maxsize=1
        )
        send_lock = asyncio.Lock()
        dropped_windows = 0

        async def send_json(payload: dict[str, Any]) -> None:
            async with send_lock:
                await websocket.send_json(payload)

        async def emotion_worker() -> None:
            nonlocal dropped_windows
            while True:
                generation, sequence, start, end, pcm = await emotion_queue.get()
                path = None
                try:
                    # A lease, not a bare services() read: HTTP middleware never
                    # runs for websockets, so without this an admin config apply
                    # could close the runtime while this window is being scored.
                    with state.lease() as runtime:
                        if runtime.emotion is None:
                            continue
                        path = handler.window_path(pcm)
                        result = await run_in_threadpool(
                            partial(
                                runtime.emotion.analyze_audio,
                                path,
                                channel_mode="split_channels",
                            )
                        )
                    if generation != handler.generation:
                        continue
                    dropped = dropped_windows
                    dropped_windows = 0
                    await send_json(
                        {
                            "type": "emotion",
                            "sequence": sequence,
                            "startSeconds": start,
                            "endSeconds": end,
                            "droppedWindows": dropped,
                            "tracks": serialize(result.tracks),
                        }
                    )
                except (SpeakerRecognitionError, ValueError) as exc:
                    if generation == handler.generation:
                        await send_json(
                            {"type": "error", "error": type(exc).__name__, "detail": str(exc)}
                        )
                finally:
                    if path is not None:
                        path.unlink(missing_ok=True)
                    emotion_queue.task_done()

        worker_task = asyncio.create_task(emotion_worker()) if emotion_active else None
        await send_json(
            {
                "type": "ready",
                "format": {
                    "encoding": "pcm_s16le",
                    "sampleRate": handler.sample_rate,
                    "channels": handler.channels,
                    "channelLayout": ["speaker_0", "speaker_1"],
                    "frameBytes": handler.frame_bytes,
                },
                "commands": ["process", "reset", "close"],
                "emotion": {
                    "enabled": emotion_active,
                    "available": state.config.emotion.enabled,
                    "windowSeconds": state.config.emotion.window_seconds,
                    "hopSeconds": state.config.emotion.hop_seconds,
                },
            }
        )
        try:
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                try:
                    if message.get("bytes") is not None:
                        await send_json(handler.append(message["bytes"]))
                        if emotion_active:
                            for sequence, start, end, pcm in handler.emotion_windows(
                                state.config.emotion.window_seconds,
                                state.config.emotion.hop_seconds,
                            ):
                                if emotion_queue.full():
                                    emotion_queue.get_nowait()
                                    emotion_queue.task_done()
                                    dropped_windows += 1
                                emotion_queue.put_nowait(
                                    (handler.generation, sequence, start, end, pcm)
                                )
                        continue
                    if message.get("text") is None:
                        continue
                    command = parse_stream_command(message["text"])
                    control = json.loads(message["text"])
                    metric = control.get("metric") if isinstance(control, dict) else None
                    if metric not in {None, "cosine", "l2", "hamming", "hybrid"}:
                        raise InvalidAudioError("Unsupported stream matching metric")
                    if command == "process":
                        await emotion_queue.join()
                        # Same lease requirement as the emotion worker: the
                        # stream must not race a config apply onto a closed
                        # runtime, and must not pin the runtime while idle.
                        with state.lease() as runtime:
                            with_emotion = emotion_active and runtime.emotion is not None
                            if with_emotion:
                                result, final_emotion = await run_in_threadpool(
                                    handler.process_with_emotion,
                                    runtime.pipeline,
                                    runtime.emotion,
                                    metric,
                                )
                            else:
                                result = await run_in_threadpool(
                                    handler.process, runtime.pipeline, metric
                                )
                        if with_emotion:
                            await send_json(
                                {"type": "result", **processing_payload(result, final_emotion)}
                            )
                        else:
                            await send_json({"type": "result", **processing_payload(result)})
                    elif command == "reset":
                        handler.reset()
                        while not emotion_queue.empty():
                            emotion_queue.get_nowait()
                            emotion_queue.task_done()
                        await send_json({"type": "reset", "status": "ok"})
                    else:
                        await send_json({"type": "closing"})
                        await websocket.close()
                        break
                except (SpeakerRecognitionError, ValueError) as exc:
                    await send_json(
                        {"type": "error", "error": type(exc).__name__, "detail": str(exc)}
                    )
        except WebSocketDisconnect:
            pass
        finally:
            if worker_task is not None:
                worker_task.cancel()
                with suppress(asyncio.CancelledError):
                    await worker_task

    return application


logging.basicConfig(level=os.getenv("SPEAKER_LOG_LEVEL", "INFO"))
app = create_app()
