"""Analysis routes: inference, batch processing, job control and live stream.

Reads runtime state from ``app.state`` rather than closing over the
composition root, matching the other routers under ``sa_app/api/routers/``.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
import time
from contextlib import suppress
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Body,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as StarletteUploadFile

from sa_app.api.analysis import (
    ANALYSIS_METRICS,
    AnalysisMetric,
    batch_worker_operation,
    resolve_batch_entries,
    validate_json_batch,
)
from sa_app.api.auth import bearer_authorized, bearer_from_authorization
from sa_app.api.decision_audit import record_decision
from sa_app.api.helpers import (
    batch_upload_destination,
    ensure_allowed_data_path,
    temp_upload_file,
)
from sa_app.api.inference_executor import (
    InferenceCrashError,
    InferenceRequest,
    InferenceTimeoutError,
)
from sa_app.api.job_configs import (
    ApiAnalysisBatchConfig,
    ApiAnalysisUploadConfig,
    ApiProcessFileConfig,
    parse_api_job_config,
)
from sa_app.api.reruns import prepare_api_rerun
from sa_app.api.runtime import current_services, execute_request, run_inference, with_playback
from sa_app.api.workflows import (
    analyze_data_source_file,
    begin_analysis_batch,
    run_analysis_batch,
)
from sa_app.streaming.live_stream import TelephonyLiveStreamHandler, parse_stream_command
from sa_core.exceptions import (
    EnrollmentValidationError,
    InvalidAudioError,
    SpeakerRecognitionError,
)

if TYPE_CHECKING:
    from sa_app.api.app import ServiceState

router = APIRouter()


def _allowed_path(state: ServiceState, raw: str | Path) -> Path:
    return ensure_allowed_data_path(raw, state.config.api.allowed_data_roots)


def _run_json_batch(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """Run one JSON batch body (upload batches stay multipart).

    Shared by ``POST /v1/analysis/batch`` (JSON bodies), the legacy
    ``POST /v1/data-sources/{id}/process-batch`` and
    ``POST /v1/library/process`` aliases so every batch task resolves
    through the same validation, source resolution and worker operation.
    """
    state = request.app.state.service_state
    operation, metric, speaker_id, all_metrics, source = validate_json_batch(payload)
    entries = resolve_batch_entries(
        source,
        payload["paths"],
        data_sources=request.app.state.data_sources,
        ensure_allowed_data_path=partial(_allowed_path, state),
        store_root=state.config.paths.enrollment.resolve(),
    )
    handle = begin_analysis_batch(request.app.state.job_manager, entries)
    handle.set_config(ApiAnalysisBatchConfig.model_construct(payload=payload).stored())
    # A data-source batch can serve its own files, so the progress card gets a
    # listen control for the file under processing; uploaded and library
    # batches have no such URL (uploads are deleted with the request).
    audio_url_prefix = None
    if str(source.get("type", "")) == "data-source" and str(source.get("id", "")).strip():
        audio_url_prefix = f"/v1/data-sources/{str(source['id']).strip()}/audio?path="
    try:
        return run_analysis_batch(
            state,
            handle,
            entries,
            batch_worker_operation(operation, all_metrics),
            speaker_id=speaker_id,
            metric=metric,
            audio_url_prefix=audio_url_prefix,
        )
    finally:
        request.app.state.job_manager.finish(handle.job_id)


@router.post("/v1/data-sources/{source_id}/process")
def process_data_source_audio(
    source_id: str, request: Request, payload: Annotated[dict[str, Any], Body()]
):
    state = request.app.state.service_state
    job_manager = request.app.state.job_manager
    handle = job_manager.begin(
        "analysis",
        1,
        "Ses analizi çalışıyor…",
        phase="analyze",
        controllable=True,
        job_class="shared",
    )
    handle.set_config(
        ApiProcessFileConfig.model_construct(
            source_id=source_id,
            relative_path=str(payload.get("relativePath", "")),
            operation=str(payload.get("operation", "identify")),
            metric=str(payload.get("metric") or "") or None,
            speaker_id=str(payload.get("speakerId") or "").strip() or None,
        ).stored()
    )
    try:
        return analyze_data_source_file(
            current_services(state),
            request.app.state.data_sources,
            state.config,
            source_id,
            str(payload.get("relativePath", "")),
            operation=str(payload.get("operation", "identify")),
            metric=str(payload.get("metric") or "") or None,
            speaker_id=str(payload.get("speakerId") or "").strip() or None,
            handle=handle,
        )
    except KeyError as exc:
        handle.fail(str(exc))
        raise HTTPException(status_code=404, detail="Data source is unavailable") from exc
    except (OSError, SpeakerRecognitionError, ValueError) as exc:
        handle.fail(str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        handle.fail(str(exc))
        raise
    finally:
        job_manager.finish(handle.job_id)


@router.post("/v1/data-sources/{source_id}/process-batch")
def process_data_source_audio_batch(
    source_id: str, request: Request, payload: Annotated[dict[str, Any], Body()]
):
    return _run_json_batch(request, {**payload, "source": {"type": "data-source", "id": source_id}})


@router.post("/v1/library/process")
def process_library_recordings(request: Request, payload: Annotated[dict[str, Any], Body()]):
    return _run_json_batch(request, {**payload, "source": {"type": "library"}})


@router.post("/v1/analysis/batch")
async def batch_analysis(request: Request):
    """Run one operation over many audio files.

    Multipart bodies upload the audio (the folder source kind). JSON bodies
    reference known paths in a registered data source or the enrollment
    audio store — the same contract as the legacy
    ``/v1/data-sources/{id}/process-batch`` and ``/v1/library/process``
    aliases, which both funnel through :func:`_run_json_batch`.
    """
    state = request.app.state.service_state
    job_manager = request.app.state.job_manager
    if request.headers.get("content-type", "").startswith("application/json"):
        try:
            payload = await request.json()
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail="JSON body is required for JSON batch analysis"
            ) from exc
        return await run_in_threadpool(_run_json_batch, request, payload)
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
        job_class="shared",
    )
    handle.set_config(
        ApiAnalysisUploadConfig.model_construct(
            operation=operation,
            metric=metric,
            speaker_id=speaker_id,
            all_metrics=all_metrics,
            relative_paths=relative_paths,
        ).stored()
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
                run_analysis_batch,
                state,
                handle,
                entries,
                worker_operation,
                speaker_id=speaker_id,
                metric=metric,
            )
            if worker_operation == "process":
                # Keep the uploaded tree sliceable so the detected-speaker
                # save actions can enroll from it after the request ends.
                response["retentionToken"] = request.app.state.playback.retain_tree(upload_root)
            return response
    finally:
        job_manager.finish(handle.job_id)


@router.get("/v1/jobs")
def job_history(request: Request, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    return {"jobs": request.app.state.job_store.list(limit)}


@router.get("/v1/jobs/active")
def active_job(request: Request):
    snapshot = request.app.state.job_manager.snapshot()
    return snapshot if snapshot is not None else {"active": False}


def _control_primary_job(request: Request, action: str) -> dict[str, Any]:
    """Pause, resume, or stop whatever job is currently primary.

    The legacy no-id endpoints address the primary job rather than one the
    caller named, so their failure text says "No active job to <action>" and
    their response is the post-action primary snapshot -- kept byte-for-byte
    by this helper rather than folded into :func:`_control_job_by_id`, whose
    by-id surface phrases failures and results differently.
    """
    job_manager = request.app.state.job_manager
    snapshot = job_manager.snapshot()
    if snapshot is None:
        raise HTTPException(status_code=409, detail=f"No active job to {action}")
    if not snapshot["controllable"]:
        raise HTTPException(status_code=409, detail="This job does not support controls")
    if action == "pause" and snapshot["state"] != "running":
        raise HTTPException(status_code=409, detail=f"Cannot pause a {snapshot['state']} job")
    if action == "resume" and snapshot["state"] != "paused":
        raise HTTPException(status_code=409, detail=f"Cannot resume a {snapshot['state']} job")
    if not getattr(job_manager, action)(snapshot["jobId"]):
        raise HTTPException(status_code=409, detail=f"No active job to {action}")
    return job_manager.snapshot()


@router.post("/v1/jobs/pause")
def pause_job(request: Request):
    return _control_primary_job(request, "pause")


@router.post("/v1/jobs/resume")
def resume_job(request: Request):
    return _control_primary_job(request, "resume")


@router.post("/v1/jobs/stop")
def stop_job(request: Request):
    return _control_primary_job(request, "stop")


@router.get("/v1/jobs/active/all")
def all_active_jobs(request: Request):
    """Every running job (writer first is not guaranteed; order is start order)."""
    jobs = request.app.state.job_manager.snapshots()
    return {"active": bool(jobs), "jobs": jobs}


def _control_job_by_id(request: Request, job_id: str, action: str) -> dict[str, Any]:
    job_manager = request.app.state.job_manager
    snapshot = job_manager.get(job_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Job is not active")
    if not snapshot["controllable"]:
        raise HTTPException(status_code=409, detail="This job does not support controls")
    if action == "pause" and snapshot["state"] != "running":
        raise HTTPException(status_code=409, detail=f"Cannot pause a {snapshot['state']} job")
    if action == "resume" and snapshot["state"] != "paused":
        raise HTTPException(status_code=409, detail=f"Cannot resume a {snapshot['state']} job")
    if not getattr(job_manager, action)(job_id):
        raise HTTPException(status_code=409, detail="Job is not active")
    updated = job_manager.get(job_id)
    return updated if updated is not None else snapshot


@router.post("/v1/jobs/{job_id}/pause")
def pause_job_by_id(request: Request, job_id: str):
    return _control_job_by_id(request, job_id, "pause")


@router.post("/v1/jobs/{job_id}/resume")
def resume_job_by_id(request: Request, job_id: str):
    return _control_job_by_id(request, job_id, "resume")


@router.post("/v1/jobs/{job_id}/stop")
def stop_job_by_id(request: Request, job_id: str):
    return _control_job_by_id(request, job_id, "stop")


@router.get("/v1/jobs/{job_id}")
def job_detail(request: Request, job_id: str):
    snapshot = request.app.state.job_store.get(job_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return snapshot


@router.post("/v1/jobs/{job_id}/rerun", status_code=202)
def rerun_api_job(
    request: Request, job_id: str, background_tasks: BackgroundTasks
) -> dict[str, Any]:
    """Re-run a finished JSON-API job from its stored launch configuration.

    The stored payload is untrusted input: this endpoint re-parses it through
    the typed models and delegates the boundary checks and the background
    replay to :func:`sa_app.api.reruns.prepare_api_rerun`, shared with the
    operator UI. It answers 202 with the fresh job's snapshot; the run
    reports its outcome through the new job's durable result. UI-launched
    jobs are refused here — the UI re-runs its own launches.
    """
    job_manager = request.app.state.job_manager
    store = request.app.state.job_store
    job = store.get(job_id) or job_manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job was not found")
    if job.get("state") not in {"completed", "failed", "cancelled"}:
        raise HTTPException(status_code=409, detail="Only finished jobs can be re-run")
    try:
        config = parse_api_job_config(str(job.get("kind")), job.get("config"))
    except ValidationError as exc:
        raise HTTPException(
            status_code=422, detail=f"Stored run configuration is invalid: {exc}"
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    handle = prepare_api_rerun(config, app=request.app, background_tasks=background_tasks)
    return handle.snapshot()


@router.post("/v1/embed")
async def embed(
    request: Request,
    audio_file: Annotated[UploadFile, File()],
    include_embedding: Annotated[bool, Query()] = False,
):
    state = request.app.state.service_state
    if include_embedding and not state.config.api.expose_embeddings:
        raise HTTPException(
            status_code=403, detail="Embedding responses are disabled by configuration"
        )
    async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
        return await run_in_threadpool(
            run_inference,
            state,
            request.app.state.job_manager,
            InferenceRequest(
                operation="embed",
                path=str(path),
                include_embedding=include_embedding,
            ),
        )


@router.post("/v1/verify")
async def verify(
    request: Request,
    speaker_id: Annotated[str, Form()],
    audio_file: Annotated[UploadFile, File()],
    metric: Annotated[AnalysisMetric | None, Form()] = None,
):
    state = request.app.state.service_state
    async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
        payload = await run_in_threadpool(
            run_inference,
            state,
            request.app.state.job_manager,
            InferenceRequest(
                operation="verify",
                path=str(path),
                speaker_id=speaker_id,
                metric=metric,
            ),
        )
        if state.config.api.decision_audit:
            record_decision(
                request.app.state.decision_audit,
                operation="verify",
                subject=audio_file.filename,
                speaker_id=payload.get("speakerId"),
                decision=payload.get("decision"),
                score=payload.get("similarity"),
                threshold=payload.get("threshold"),
                metric=payload.get("metric"),
            )
        return with_playback(request.app.state.playback, payload, path)


@router.post("/v1/identify")
async def identify(
    request: Request,
    audio_file: Annotated[UploadFile, File()],
    metric: Annotated[AnalysisMetric | None, Form()] = None,
    all_metrics: Annotated[bool, Form()] = False,
):
    state = request.app.state.service_state
    async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
        payload = await run_in_threadpool(
            run_inference,
            state,
            request.app.state.job_manager,
            InferenceRequest(
                operation="identify_metrics" if all_metrics else "identify",
                path=str(path),
                metric=metric,
            ),
        )
        if state.config.api.decision_audit and not all_metrics:
            record_decision(
                request.app.state.decision_audit,
                operation="identify",
                subject=audio_file.filename,
                speaker_id=payload.get("identity"),
                decision=payload.get("decision"),
                score=payload.get("similarity"),
                metric=payload.get("metric"),
            )
        return with_playback(request.app.state.playback, payload, path)


@router.post("/v1/diarize")
async def diarize(request: Request, audio_file: Annotated[UploadFile, File()]):
    state = request.app.state.service_state
    async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
        payload = await run_in_threadpool(
            run_inference,
            state,
            request.app.state.job_manager,
            InferenceRequest(operation="diarize", path=str(path)),
        )
        return with_playback(request.app.state.playback, payload, path)


@router.post("/v1/process")
async def process(
    request: Request,
    audio_file: Annotated[UploadFile, File()],
    metric: Annotated[AnalysisMetric | None, Form()] = None,
):
    state = request.app.state.service_state
    async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
        payload = await run_in_threadpool(
            run_inference,
            state,
            request.app.state.job_manager,
            InferenceRequest(
                operation="process",
                path=str(path),
                metric=metric,
                filename=audio_file.filename,
            ),
        )
        if state.config.api.decision_audit:
            model_key = (payload.get("processing") or {}).get("embeddingModel")
            for speaker in payload.get("speakers") or []:
                record_decision(
                    request.app.state.decision_audit,
                    operation="process",
                    subject=audio_file.filename,
                    speaker_id=speaker.get("identity"),
                    decision=speaker.get("decision"),
                    score=speaker.get("similarity"),
                    metric=speaker.get("metric"),
                    model_key=model_key,
                )
        return with_playback(request.app.state.playback, payload, path)


@router.post("/v1/emotion")
async def analyze_emotion(request: Request, audio_file: Annotated[UploadFile, File()]):
    state = request.app.state.service_state
    async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
        payload = await run_in_threadpool(
            run_inference,
            state,
            request.app.state.job_manager,
            InferenceRequest(operation="emotion", path=str(path), filename=audio_file.filename),
        )
        return with_playback(request.app.state.playback, payload, path)


@router.websocket("/v1/stream")
async def live_stream(websocket: WebSocket, emotion: bool = False):
    state = websocket.app.state.service_state
    # HTTP middleware never runs for websockets, so the stream has to apply
    # the auth and rate-limit policy itself; without this an `auth_required`
    # deployment would keep full inference open over the socket.
    settings = state.config.api
    if settings.auth_required:
        supplied = bearer_from_authorization(websocket.headers.get("Authorization"))
        if supplied is None:
            # Browsers cannot set headers on a WebSocket handshake, so the
            # token may also arrive as a query parameter.
            supplied = websocket.query_params.get("token")
        if not bearer_authorized(supplied, settings):
            await websocket.accept()
            await websocket.send_json(
                {"type": "error", "error": "UNAUTHORIZED", "detail": "A valid token is required"}
            )
            await websocket.close(code=4401)
            return
    if settings.rate_limit_requests > 0:
        limiter = websocket.app.state.rate_limiter
        client = websocket.client.host if websocket.client else "unknown"
        retry_after = limiter.check(
            client,
            time.monotonic(),
            limit=settings.rate_limit_requests,
            window_seconds=settings.rate_limit_window_seconds,
            max_clients=settings.rate_limit_max_clients,
        )
        if retry_after is not None:
            await websocket.accept()
            await websocket.send_json(
                {
                    "type": "error",
                    "error": "RATE_LIMITED",
                    "detail": "Too many connections",
                    "retryAfterSeconds": retry_after,
                }
            )
            await websocket.close(code=4429)
            return
    await websocket.accept()
    handler = TelephonyLiveStreamHandler(state.config.audio.max_duration_seconds)
    emotion_active = emotion and state.config.emotion.enabled
    emotion_queue: asyncio.Queue[tuple[int, int, float, float, bytes]] = asyncio.Queue(maxsize=1)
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
                    # Write the window to a temp wav so the child can read it.
                    import tempfile as _tf
                    from pathlib import Path as _P

                    with _tf.NamedTemporaryFile(delete=False, suffix=".wav") as _h:
                        _path = _P(_h.name)
                    import wave as _wave

                    with _wave.open(str(_path), "wb") as _out:
                        _out.setnchannels(handler.channels)
                        _out.setsampwidth(handler.sample_width_bytes)
                        _out.setframerate(handler.sample_rate)
                        _out.writeframes(pcm)
                    path = _path
                    result = await run_in_threadpool(
                        execute_request,
                        state,
                        InferenceRequest(
                            operation="emotion",
                            path=str(path),
                            channel_mode="split_channels",
                        ),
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
                        "tracks": result.get("tracks", []) if isinstance(result, dict) else [],
                    }
                )
            except Exception as exc:  # noqa: BLE001 - the worker must survive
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
                if metric not in ANALYSIS_METRICS:
                    raise InvalidAudioError("Unsupported stream matching metric")
                if command == "process":
                    await emotion_queue.join()
                    if not handler._pcm:
                        await send_json(
                            {
                                "type": "error",
                                "error": "InvalidAudioError",
                                "detail": "No PCM audio has been received",
                            }
                        )
                        continue
                    path = handler._write_wav(bytes(handler._pcm))
                    try:
                        with state.lease() as runtime:
                            with_emotion = emotion_active and runtime.emotion is not None
                            result = await run_in_threadpool(
                                execute_request,
                                state,
                                InferenceRequest(
                                    operation="process",
                                    path=str(path),
                                    metric=metric,
                                    channel_mode="split_channels",
                                    include_emotion=with_emotion,
                                ),
                            )
                        await send_json({"type": "result", **result})
                    except (
                        SpeakerRecognitionError,
                        ValueError,
                        InferenceCrashError,
                        InferenceTimeoutError,
                    ) as exc:
                        await send_json(
                            {"type": "error", "error": type(exc).__name__, "detail": str(exc)}
                        )
                    finally:
                        path.unlink(missing_ok=True)
                        handler.reset()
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
                await send_json({"type": "error", "error": type(exc).__name__, "detail": str(exc)})
    except WebSocketDisconnect:
        pass
    finally:
        if worker_task is not None:
            worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await worker_task
