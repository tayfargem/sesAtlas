import asyncio
import csv
import hmac
import json
import logging
import os
import sqlite3
import tempfile
import time
import uuid
from contextlib import asynccontextmanager, contextmanager, suppress
from contextvars import ContextVar
from dataclasses import asdict
from functools import partial
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import Annotated, Any, Literal, cast

import numpy as np
import soundfile as sf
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
from fastapi.responses import FileResponse, JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as StarletteUploadFile

from speaker_recognition import __version__
from speaker_recognition.audio import TelephonyLiveStreamHandler, parse_stream_command
from speaker_recognition.benchmark import (
    delete_benchmark_run,
    list_benchmark_runs,
    load_benchmark_run,
    restore_benchmark_run,
)
from speaker_recognition.benchmark.runner import run_benchmark
from speaker_recognition.config import ApplicationConfig, load_config
from speaker_recognition.config.models import (
    MatchingMetric,
    compute_fingerprint,
    extract_extraction_config,
)
from speaker_recognition.data_sources import (
    AUDIO_SUFFIXES,
    DataSourceRegistry,
    collect_speakers,
    compile_speaker_pattern,
    database_inventory,
    detect_folder_layout,
    folder_inventory,
    inspect_source,
    library_store_stats,
)
from speaker_recognition.embedding.registry import known_embedding_models
from speaker_recognition.enrollment import (
    analyze_gsm_folder,
    analyze_named_gsm_folder,
    enroll_batch,
    entries_from_directory,
    entries_from_external_mapping,
    entries_from_gsm_directory,
    entries_from_manifest,
    filter_entries_by_phones,
    gsm_inventory,
    register_gsm_recordings_split,
    serialize_gsm_report,
    write_gsm_csv_report,
)
from speaker_recognition.enrollment.coherence import (
    ALL_CHECKS,
    build_coherence_report,
    current_extraction_fingerprint,
    mismatched_speaker_ids,
)
from speaker_recognition.enrollment.dedup import (
    detect_duplicates,
    merge_cluster,
)
from speaker_recognition.exceptions import (
    EnrollmentValidationError,
    InvalidAudioError,
    NoSpeechDetectedError,
    SpeakerNotFoundError,
    SpeakerRecognitionError,
)
from speaker_recognition.pipeline import ApplicationServices, create_services
from speaker_recognition.resources import (
    detect_cpu_budget,
    detect_memory_budget_mb,
    detect_thread_budget,
)
from speaker_recognition.utils.device import resolve_device
from speaker_recognition.utils.request_context import request_id_context
from speaker_recognition.utils.speaker_ids import generate_unique_speaker_id
from speaker_recognition.versions import ALGORITHM_VERSIONS

from .analysis import (
    ANALYSIS_METRICS,
    ANALYSIS_OPERATIONS,
    batch_worker_operation,
    resolve_batch_entries,
    validate_json_batch,
)
from .audit import emit_audit_event
from .exception_handlers import register_handlers
from .helpers import temp_upload_file
from .inference_executor import (
    InferenceCrashError,
    InferenceRequest,
    InferenceTimeoutError,
    create_inference_executor,
)
from .jobs import JobHandle, JobManager
from .local_path_picker import select_local_path
from .persistent_jobs import JobStore
from .playback import PlaybackStore, audio_media_type
from .routers.ui import router as ui_router
from .serializers import processing_payload, serialize, serialize_reference

logger = logging.getLogger("speaker_recognition.api")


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
    request_lease: ContextVar[dict[str, Any] | None] = ContextVar("request_lease", default=None)

    def ensure_allowed_data_path(path: str | Path) -> Path:
        from .helpers import ensure_allowed_data_path as _helpers_ensure

        return _helpers_ensure(path, state.config.api.allowed_data_roots)

    def with_playback(payload: dict[str, Any], path: Path) -> dict[str, Any]:
        payload["playbackToken"] = playback.retain(path)
        return payload

    def resolve_process_source(source: dict[str, Any]) -> Path:
        """Resolve the audio behind a detected-speaker save request.

        ``source`` is either a retained upload or folder-batch tree (``token``,
        plus an optional ``path`` inside the tree for batch rows) or an absolute
        server path that was already validated to live inside the enrollment
        audio store or a registered folder source.
        """
        token = str(source.get("token") or "").strip()
        raw_path = str(source.get("path") or "").strip()
        if token:
            try:
                root = playback.resolve(token)
            except KeyError as exc:
                raise HTTPException(
                    status_code=410,
                    detail="Bu analizin sesi sunucuda artık saklanmıyor (saklama süresi doldu). "
                    "Lütfen analizi yeniden çalıştırın ve kaydı hemen yapın.",
                ) from exc
            if not raw_path:
                return root
            resolved_root = root.resolve()
            candidate = (root / raw_path).resolve()
            if candidate != resolved_root and not candidate.is_relative_to(resolved_root):
                raise HTTPException(status_code=422, detail="Ses yolu saklama alanının dışında")
            if not candidate.is_file():
                raise HTTPException(status_code=404, detail="Saklanan ses dosyası bulunamadı")
            return candidate
        if not raw_path:
            raise HTTPException(status_code=422, detail="source.token veya source.path gerekli")
        candidate = Path(raw_path).expanduser().resolve()
        store_root = state.config.paths.enrollment.resolve()
        if candidate.is_file() and store_root in candidate.parents:
            return candidate
        for item in data_sources.list():
            if item["sourceType"] != "folder":
                continue
            try:
                root = ensure_allowed_data_path(item["path"]).resolve()
            except (OSError, ValueError):
                continue
            if candidate.is_file() and candidate.is_relative_to(root):
                return candidate
        raise HTTPException(
            status_code=422,
            detail="Ses yolu tanınan bir veri kaynağı veya kütüphane deposu içinde değil",
        )

    def _checkpoint_advance(handle: JobHandle, done: int, total: int, current: str) -> None:
        handle.checkpoint()
        handle.advance(current=current)

    def _checkpoint_update(handle: JobHandle, done: int, total: int, current: str) -> None:
        handle.checkpoint()
        handle.update(done=done, total=total, current=current)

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

    application.include_router(ui_router)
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
        holder = request_lease.get()
        if holder is None:
            return state.get()
        runtime = holder.get("runtime")
        if runtime is None:
            manager = state.lease()
            runtime = manager.__enter__()
            holder.update(manager=manager, runtime=runtime)
        return runtime

    def _execute_request(request: InferenceRequest) -> dict[str, Any]:
        """Run one analysis request through the configured (isolated) executor."""
        executor = create_inference_executor(state.config, services=services)
        return executor.run(request, config=state.config)

    def _run_inference(request: InferenceRequest) -> dict[str, Any]:
        """Run one analysis request outside the API process when configured.

        Heavy native inference (sherpa-onnx / onnxruntime / ctranslate2) executes
        in a supervised child process by default so a segfault or CUDA abort can
        never take this API worker down mid-request. The single-slot JobManager
        also serializes analysis against bulk enrollment.
        """
        job_manager.begin("analysis", 0, "Ses analizi çalışıyor…")
        try:
            return _execute_request(request)
        finally:
            job_manager.finish()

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

    def validated_config(payload: dict[str, Any]) -> ApplicationConfig:
        try:
            return ApplicationConfig.model_validate(payload)
        except ValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail=exc.errors(include_url=False, include_context=False),
            ) from exc

    def validated_runtime_config(payload: dict[str, Any]) -> ApplicationConfig:
        return validated_config(payload)

    # helpers: batch_upload_destination -> imported, save_upload -> temp_upload_file
    # keep thin wrappers delegating to helpers to avoid duplication
    def _batch_upload_destination(root: Path, relative_path: str) -> Path:
        from .helpers import batch_upload_destination as _helpers_batch

        return _helpers_batch(root, relative_path)

    # expose as same name for existing call-sites (delegates, not duplicate logic)
    batch_upload_destination = _batch_upload_destination

    async def save_upload(upload: UploadFile) -> Path:  # noqa: D401 - thin wrapper, real logic in helpers.temp_upload_file
        # Use helper's logic but keep simple return-path semantics for legacy endpoints
        # (new code should use `async with temp_upload_file(...) as path:`)
        max_bytes = state.config.api.max_upload_bytes
        payload = await upload.read(max_bytes + 1)
        if len(payload) > max_bytes:
            raise HTTPException(status_code=413, detail="Uploaded audio exceeds max_upload_bytes")
        suffix = Path(upload.filename or "audio.wav").suffix or ".wav"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
            handle.write(payload)
        return Path(handle.name)

    async def save_batch_upload(upload: UploadFile, root: Path, relative_path: str) -> Path:
        from .helpers import batch_upload_destination as _helpers_batch

        destination = _helpers_batch(root, relative_path)
        payload = await upload.read()
        if len(payload) > state.config.api.max_upload_bytes:
            raise HTTPException(status_code=413, detail="Uploaded audio exceeds max_upload_bytes")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
        return destination

    @application.get("/v1/benchmarks")
    def benchmark_history(limit: Annotated[int, Query(ge=1, le=500)] = 100):
        return {
            "runs": list_benchmark_runs(state.config.benchmark.history_directory, limit),
            "historyDirectory": str(state.config.benchmark.history_directory),
        }

    @application.get("/v1/benchmarks/{run_id}")
    def benchmark_run_detail(run_id: str):
        record = load_benchmark_run(state.config.benchmark.history_directory, run_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Benchmark run was not found")
        return record

    @application.delete("/v1/benchmarks/{run_id}", status_code=204)
    def delete_run_history(run_id: str):
        deleted = delete_benchmark_run(state.config.benchmark.history_directory, run_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Benchmark run was not found")
        return None

    @application.post("/v1/benchmarks/{run_id}/undelete", status_code=204)
    def undelete_run_history(run_id: str):
        restored = restore_benchmark_run(state.config.benchmark.history_directory, run_id)
        if not restored:
            raise HTTPException(status_code=404, detail="Deleted benchmark run was not found")
        return None

    @application.get("/v1/benchmark-datasets")
    def benchmark_datasets():
        roots = [Path("data/manifests")]
        roots.extend(
            Path(item["path"])
            for item in data_sources.list()
            if item.get("enabled") and item.get("sourceType") == "folder"
        )
        datasets: list[dict[str, Any]] = []
        for source in data_sources.list():
            if not source.get("enabled") or source.get("sourceType") != "folder":
                continue
            inventory = folder_inventory(Path(source["path"]))
            rows = sum(item["fileCount"] for item in inventory if item["speakerId"] != "unassigned")
            if rows:
                datasets.append(
                    {
                        "name": f"{source['name']} · klasör veri seti",
                        "path": f"__source__:{source['id']}",
                        "rows": rows,
                        "columns": ["path", "speaker_id", "is_known"],
                        "existingAudioFiles": rows,
                        "ready": True,
                        "dataSourceId": source["id"],
                    }
                )
        seen: set[Path] = set()
        for root in roots:
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*.csv")):
                resolved = path.resolve()
                if resolved in seen or path.name.endswith(".example.csv"):
                    continue
                seen.add(resolved)
                try:
                    with resolved.open("r", encoding="utf-8", newline="") as handle:
                        reader = csv.DictReader(handle)
                        rows = list(reader)
                        columns = reader.fieldnames or []
                    usable = "path" in columns and bool(
                        {"speaker_id", "expected_speaker"} & set(columns)
                    )
                    existing_audio = sum(
                        1 for row in rows if Path(row.get("path", "")).expanduser().is_file()
                    )
                    datasets.append(
                        {
                            "name": resolved.stem,
                            "path": str(resolved),
                            "rows": len(rows),
                            "columns": columns,
                            "existingAudioFiles": existing_audio,
                            "ready": usable and existing_audio == len(rows) and bool(rows),
                        }
                    )
                except (OSError, UnicodeError, csv.Error):
                    continue
        return {"datasets": datasets}

    def run_builtin_smoke_benchmark(options: dict[str, Any]) -> dict[str, Any]:
        """Run a deterministic, isolated end-to-end baseline without user data."""
        handle = job_manager.begin("benchmark", 4, "Hazır doğrulama hazırlanıyor…")
        try:
            candidate = state.config.model_copy(deep=True)
            candidate.embedding.provider = "fake"
            candidate.embedding.model = "deterministic"
            candidate.embedding.window_seconds = 0.5
            candidate.embedding.window_hop_seconds = 0.25
            candidate.embedding.min_segment_seconds = 0.1
            candidate.vad.enabled = False
            candidate.diarization.enabled = False
            candidate.emotion.enabled = False
            candidate.search.backend = "numpy"
            candidate.search.metric = cast(MatchingMetric, str(options.get("metric", "cosine")))
            candidate.search.on_mismatch = "rebuild"
            profile = candidate.identification.profile_for(candidate.search.metric)
            profile.similarity_threshold = float(options.get("similarityThreshold", 0.7))
            profile.min_top1_top2_margin = float(options.get("margin", 0.0))
            if candidate.search.metric == "cosine":
                candidate.identification.similarity_threshold = profile.similarity_threshold
                candidate.identification.min_top1_top2_margin = profile.min_top1_top2_margin
            else:
                candidate.identification.metric_profiles[candidate.search.metric] = profile
            candidate.enrollment.min_total_speech_seconds = 0.1
            candidate.enrollment.min_reference_speech_seconds = 0.1
            candidate.enrollment.max_total_speech_seconds = 10.0
            candidate.benchmark.warmup_runs = int(options.get("warmupRuns", 0))
            candidate.benchmark.test_runs = int(options.get("testRuns", 4))
            return _builtin_smoke_body(candidate, options, handle)
        except Exception as exc:
            handle.fail(str(exc))
            raise
        finally:
            job_manager.finish()

    def _builtin_smoke_body(
        candidate: ApplicationConfig, options: dict[str, Any], handle: Any
    ) -> dict[str, Any]:
        with tempfile.TemporaryDirectory(prefix="speaker-smoke-") as directory:
            root = Path(directory)
            candidate.paths.database = root / "baseline.db"
            candidate.paths.index = root / "baseline.index"
            candidate.paths.enrollment = root / "enrollment"
            candidate = ApplicationConfig.model_validate(candidate.model_dump())
            sample_rate = 16_000
            timeline = np.arange(sample_rate, dtype=np.float32) / sample_rate
            manifest_rows: list[tuple[Path, str, bool]] = []
            runtime = create_services(candidate)
            try:
                for speaker_id, frequency in (("baseline-a", 260.0), ("baseline-b", 610.0)):
                    reference = root / f"{speaker_id}-reference.wav"
                    query = root / f"{speaker_id}-query.wav"
                    reference_samples = 0.35 * np.sin(2 * np.pi * frequency * timeline)
                    sf.write(reference, reference_samples, sample_rate)
                    sf.write(
                        query,
                        0.32 * np.sin(2 * np.pi * frequency * timeline + 0.15),
                        sample_rate,
                    )
                    runtime.enrollment.enroll(speaker_id, [reference])
                    manifest_rows.append((query, speaker_id, True))
                unknown = root / "unknown.wav"
                sf.write(unknown, 0.35 * np.sin(2 * np.pi * 1200 * timeline), sample_rate)
                manifest_rows.extend([(unknown, "unknown", False), (unknown, "unknown", False)])
                manifest = root / "builtin-smoke.csv"
                with manifest.open("w", encoding="utf-8", newline="") as manifest_handle:
                    writer = csv.writer(manifest_handle)
                    writer.writerow(["path", "speaker_id", "is_known"])
                    writer.writerows(manifest_rows)
                handle.update(total=candidate.benchmark.test_runs)
                return run_benchmark(
                    runtime,
                    manifest,
                    progress_cb=lambda done, total, current: handle.advance(
                        current=Path(current).name
                    ),
                )
            finally:
                runtime.close()

    def execute_benchmark(manifest: Path, options: dict[str, Any]) -> dict[str, Any]:
        handle = job_manager.begin("benchmark", 0, "Yapılandırma hazırlanıyor…")
        try:
            candidate = state.config.model_copy(deep=True)
            try:
                if "metric" in options:
                    candidate.search.metric = options["metric"]
                if "similarityThreshold" in options:
                    profile = candidate.identification.profile_for(candidate.search.metric)
                    profile.similarity_threshold = float(options["similarityThreshold"])
                    if candidate.search.metric == "cosine":
                        candidate.identification.similarity_threshold = profile.similarity_threshold
                    else:
                        candidate.identification.metric_profiles[candidate.search.metric] = profile
                if "margin" in options:
                    profile = candidate.identification.profile_for(candidate.search.metric)
                    profile.min_top1_top2_margin = float(options["margin"])
                    if candidate.search.metric == "cosine":
                        candidate.identification.min_top1_top2_margin = profile.min_top1_top2_margin
                    else:
                        candidate.identification.metric_profiles[candidate.search.metric] = profile
                # Every manifest row runs exactly once; test_runs/warmup_runs are legacy
                # knobs that no longer influence dashboard-driven runs.
                candidate.benchmark.warmup_runs = 0
                candidate = ApplicationConfig.model_validate(candidate.model_dump())
            except (TypeError, ValueError, ValidationError) as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            handle.update(current="Servisler/model yükleniyor…")
            runtime = create_services(candidate)
            try:
                handle.update(current="Koşum başlatılıyor…")

                def report_progress(done: int, total: int, current: str) -> None:
                    handle.update(done=done, total=total, current=Path(current).name)

                return run_benchmark(
                    runtime,
                    manifest,
                    progress_cb=report_progress,
                )
            except Exception as exc:
                handle.fail(str(exc))
                raise
            finally:
                runtime.close()
        finally:
            job_manager.finish()

    @application.post("/v1/benchmarks/run")
    def run_dashboard_benchmark(payload: Annotated[dict[str, Any], Body()]):
        dataset_path = str(payload.get("datasetPath", ""))
        options = payload.get("configuration") or {}
        if dataset_path == "__builtin_smoke__":
            return {"status": "COMPLETED", "report": run_builtin_smoke_benchmark(options)}
        generated_manifest: Path | None = None
        if dataset_path.startswith("__source__:"):
            source_id = dataset_path.partition(":")[2]
            try:
                source = data_sources.get(source_id)
                ensure_allowed_data_path(source["path"])
                if source["sourceType"] != "folder":
                    raise ValueError("Benchmark source must be a folder")
                with tempfile.NamedTemporaryFile(
                    mode="w", delete=False, suffix=".csv", encoding="utf-8", newline=""
                ) as handle:
                    writer = csv.writer(handle)
                    writer.writerow(["path", "speaker_id", "is_known"])
                    speaker_pattern = data_sources.speaker_pattern(source_id)
                    for speaker in folder_inventory(Path(source["path"]), speaker_pattern):
                        if speaker["speakerId"] == "unassigned":
                            continue
                        for relative_path in speaker["files"]:
                            writer.writerow(
                                [
                                    str(Path(source["path"]) / relative_path),
                                    speaker["speakerId"],
                                    "true",
                                ]
                            )
                    generated_manifest = Path(handle.name)
                manifest = generated_manifest
            except (KeyError, OSError, ValueError) as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        else:
            try:
                manifest = ensure_allowed_data_path(dataset_path)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            if not manifest.is_file() or manifest.suffix.lower() != ".csv":
                raise HTTPException(
                    status_code=422, detail="A readable CSV datasetPath is required"
                )
            report = execute_benchmark(manifest, options)
        finally:
            if generated_manifest is not None:
                generated_manifest.unlink(missing_ok=True)
        response = {"status": "COMPLETED", "report": report}
        if dataset_path.startswith("__source__:"):
            response["scientificValidity"] = "SMOKE_ONLY"
            response["warnings"] = [
                "Aynı klasörün kayıt ve sorgu için kullanımı bağımsız model kalitesi ölçmez. "
                "Bilimsel sonuç için ayrı session/recording split manifesti kullanın."
            ]
        return response

    @application.get("/v1/data-sources")
    def list_data_sources():
        sources = [
            item
            for item in data_sources.list()
            if any(
                Path(item["path"]).resolve() == root
                or Path(item["path"]).resolve().is_relative_to(root)
                for root in (
                    path.expanduser().resolve() for path in state.config.api.allowed_data_roots
                )
            )
        ]
        database = state.config.paths.database
        already_registered = any(Path(item["path"]) == database.resolve() for item in sources)
        if database.is_file() and not already_registered:
            active = inspect_source(database, "database")
            sources.insert(
                0,
                {
                    "id": "active-database",
                    "name": "Aktif konuşmacı veritabanı",
                    "enabled": True,
                    "managed": False,
                    **active,
                },
            )
        store_root = state.config.paths.enrollment.resolve()
        sources.append(
            {
                "id": "library-store",
                "name": "Kütüphane (saklanan referans kayıtları)",
                "enabled": state.config.enrollment.store_reference_audio,
                "managed": False,
                "sourceType": "library",
                "path": str(store_root),
                "stats": library_store_stats(store_root),
            }
        )
        return {"sources": sources}

    @application.get("/v1/data-sources/{source_id}/inventory")
    def data_source_inventory(source_id: str):
        if source_id == "active-database":
            return {
                "sourceId": source_id,
                "sourceType": "database",
                "items": database_inventory(state.config.paths.database),
            }
        try:
            source = data_sources.get(source_id)
            ensure_allowed_data_path(source["path"])
            if source["sourceType"] == "folder" and source.get("folderLayout") == "gsm":
                runtime = services()
                enrollment_config = state.config.enrollment
                phones, warnings = gsm_inventory(
                    Path(source["path"]),
                    preprocessor=runtime.enrollment.preprocessor,
                    vad=runtime.enrollment.vad,
                    use_channel_sides=enrollment_config.gsm_use_channel_sides,
                    extract_roles=enrollment_config.gsm_extract_roles,
                )
                if enrollment_config.gsm_use_channel_sides:
                    items = [
                        {
                            "speakerId": f"{item['phone']}_left_{item['leftRole']}",
                            "fileCount": item["validCount"],
                        }
                        for item in phones
                    ] + [
                        {
                            "speakerId": f"{item['phone']}_right_{item['rightRole']}",
                            "fileCount": item["validCount"],
                        }
                        for item in phones
                    ]
                else:
                    items = [
                        {
                            "speakerId": f"{item['phone']}_{role}",
                            "fileCount": item["validCount"],
                        }
                        for item in phones
                        for role in item.get("extractedRoles", [])
                    ]
                return {
                    "sourceId": source_id,
                    "sourceType": source["sourceType"],
                    "folderLayout": "gsm",
                    "phones": phones,
                    "warnings": warnings,
                    "items": items,
                }
            return {
                "sourceId": source_id,
                "sourceType": source["sourceType"],
                "folderLayout": source.get("folderLayout") or "flat",
                "items": data_sources.inventory(source_id),
            }
        except (
            KeyError,
            OSError,
            SpeakerRecognitionError,
            ValueError,
            sqlite3.DatabaseError,
        ) as exc:
            raise HTTPException(status_code=404, detail="Data source is unavailable") from exc

    def selected_speaker_ids(payload: dict[str, Any], available: list[str]) -> list[str]:
        from .helpers import selected_speaker_ids as _helpers_select

        return _helpers_select(payload, available)

    @application.post("/v1/data-sources/{source_id}/enroll")
    def enroll_from_data_source(source_id: str, payload: Annotated[dict[str, Any], Body()]):
        handle = job_manager.begin(
            "enroll", 0, "Envanter taranıyor…", phase="enroll", controllable=True
        )
        try:
            source = data_sources.get(source_id)
            ensure_allowed_data_path(source["path"])
            runtime = services()
            if source["sourceType"] == "folder" and source.get("folderLayout") == "gsm":
                enrollment_config = state.config.enrollment
                if str(payload.get("gsmMode", "roles")) == "split":
                    selected_phones = {
                        str(item) for item in payload.get("speakerIds", []) if str(item)
                    }
                    reports = register_gsm_recordings_split(
                        Path(source["path"]),
                        runtime.enrollment,
                        selected_phones=selected_phones or None,
                        progress_cb=partial(_checkpoint_update, handle),
                    )
                    return serialize(reports)
                phones, _warnings = gsm_inventory(
                    Path(source["path"]),
                    preprocessor=runtime.enrollment.preprocessor,
                    vad=runtime.enrollment.vad,
                    use_channel_sides=enrollment_config.gsm_use_channel_sides,
                    extract_roles=enrollment_config.gsm_extract_roles,
                    max_correlation=enrollment_config.gsm_max_correlation,
                    min_energy=enrollment_config.gsm_min_channel_energy,
                )
                available_phones = [str(item["phone"]) for item in phones]
                selected = set(selected_speaker_ids(payload, available_phones))
                entries = filter_entries_by_phones(
                    entries_from_gsm_directory(
                        Path(source["path"]),
                        preprocessor=runtime.enrollment.preprocessor,
                        vad=runtime.enrollment.vad,
                        use_channel_sides=enrollment_config.gsm_use_channel_sides,
                        extract_roles=enrollment_config.gsm_extract_roles,
                        max_correlation=enrollment_config.gsm_max_correlation,
                        min_energy=enrollment_config.gsm_min_channel_energy,
                        customer_label=enrollment_config.gsm_customer_label,
                        cc_label=enrollment_config.gsm_cc_label,
                    ),
                    selected,
                )
                if not entries:
                    raise ValueError("No selected phone number has enrollable recordings")
                handle.update(
                    done=0, total=len(entries), current="Kayıt başlatılıyor…", phase="enroll"
                )
                return serialize(
                    enroll_batch(
                        runtime.enrollment,
                        entries,
                        source["path"],
                        progress_cb=partial(_checkpoint_advance, handle),
                    )
                )
            inventory = data_sources.inventory(source_id)
            available = [str(item["speakerId"]) for item in inventory]
            selected = set(selected_speaker_ids(payload, available))
            if source["sourceType"] == "folder":
                entries = [
                    item
                    for item in entries_from_directory(
                        Path(source["path"]),
                        payload.get("fixedChannelIndex"),
                        data_sources.speaker_pattern(source_id),
                    )
                    if item.speaker_id in selected
                ]
                if not entries:
                    raise ValueError("No selected speaker has audio files in this source")
                handle.update(
                    done=0, total=len(entries), current="Kayıt başlatılıyor…", phase="enroll"
                )
                return serialize(
                    enroll_batch(
                        services().enrollment,
                        entries,
                        source["path"],
                        progress_cb=partial(_checkpoint_advance, handle),
                    )
                )

            runtime = services()
            connection = sqlite3.connect(
                f"file:{Path(source['path']).resolve()}?mode=ro", uri=True, timeout=5.0
            )
            connection.row_factory = sqlite3.Row
            imported: list[dict[str, Any]] = []
            handle.update(total=len(selected), current="Veritabanından içe aktarılıyor…")
            try:
                for speaker_id in sorted(selected):
                    handle.checkpoint()
                    try:
                        row = connection.execute(
                            """SELECT s.external_id, s.display_name, p.embedding, p.dimension,
                                      p.reference_count
                               FROM speakers s JOIN speaker_profiles p ON p.speaker_id=s.id
                               WHERE s.external_id=? AND s.active=1 AND p.model_key=?""",
                            (speaker_id, runtime.embedder.model_key),
                        ).fetchone()
                        if row is None:
                            imported.append(
                                {"speakerId": speaker_id, "status": "INCOMPATIBLE_MODEL"}
                            )
                            continue
                        embedding = np.frombuffer(row["embedding"], dtype="<f4").copy()
                        if embedding.size != int(row["dimension"]):
                            imported.append({"speakerId": speaker_id, "status": "INVALID_VECTOR"})
                            continue
                        runtime.repository.upsert_profile(
                            speaker_id,
                            row["display_name"],
                            runtime.embedder.model_key,
                            embedding,
                            int(row["reference_count"]),
                            [],
                        )
                        imported.append({"speakerId": speaker_id, "status": "ENROLLED"})
                    finally:
                        handle.advance(current=speaker_id)
            finally:
                connection.close()
            runtime.enrollment.rebuild_search_index()
            enrolled = sum(item["status"] == "ENROLLED" for item in imported)
            return {
                "status": "COMPLETED" if enrolled == len(imported) else "PARTIAL",
                "totalSpeakers": len(imported),
                "enrolledCount": enrolled,
                "failedCount": len(imported) - enrolled,
                "items": imported,
            }
        except (
            KeyError,
            OSError,
            SpeakerRecognitionError,
            ValueError,
            sqlite3.DatabaseError,
        ) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        finally:
            job_manager.finish()

    @application.post("/v1/data-sources/{source_id}/process")
    def process_data_source_audio(source_id: str, payload: Annotated[dict[str, Any], Body()]):
        try:
            source = data_sources.get(source_id)
            ensure_allowed_data_path(source["path"])
            path = data_sources.resolve_audio(source_id, str(payload.get("relativePath", "")))
        except (KeyError, OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        operation = str(payload.get("operation", "identify"))
        if operation not in ANALYSIS_OPERATIONS:
            raise HTTPException(status_code=422, detail="Unsupported operation")
        request = InferenceRequest(
            operation=ANALYSIS_OPERATIONS[operation],
            path=str(path),
            metric=payload.get("metric"),
            speaker_id=str(payload.get("speakerId", "")).strip() or None,
            filename=path.name,
        )
        return _run_inference(request)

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

    @application.get("/v1/library/recordings")
    def library_recordings():
        """Retained reference recordings of the enrolled speaker library.

        The enrollment audio store keeps one folder per speaker
        (``sha256(speaker_id)[:24]``) with a subfolder per embedding model; only
        speakers that still have at least one retained audio file are listed.
        """
        store_root = state.config.paths.enrollment.resolve()
        speakers: list[dict[str, Any]] = []
        for row in services().repository.list_speakers(include_inactive=False):
            external_id = str(row["external_id"])
            folder = store_root / sha256(external_id.encode("utf-8")).hexdigest()[:24]
            if not folder.is_dir():
                continue
            recordings = [
                {"path": str(path), "model": model_dir.name}
                for model_dir in sorted(item for item in folder.iterdir() if item.is_dir())
                for path in sorted(
                    item
                    for item in model_dir.rglob("*")
                    if item.is_file() and item.suffix.lower() in AUDIO_SUFFIXES
                )
            ]
            if recordings:
                speakers.append(
                    {
                        "speakerId": external_id,
                        "displayName": row.get("display_name"),
                        "recordings": recordings,
                    }
                )
        speakers.sort(key=lambda item: item["speakerId"])
        return {
            "storeReferenceAudio": state.config.enrollment.store_reference_audio,
            "root": str(store_root),
            "speakers": speakers,
        }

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
            return _run_json_batch(payload)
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
                response = _run_analysis_batch(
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

    @application.get("/v1/data-sources/{source_id}/files")
    def list_data_source_files(source_id: str):
        try:
            source = data_sources.get(source_id)
            ensure_allowed_data_path(source["path"])
            if source["sourceType"] != "folder":
                raise HTTPException(
                    status_code=422,
                    detail="Audio files can only be listed from folder sources",
                )
            return {
                "sourceId": source_id,
                "sourceType": source["sourceType"],
                "items": data_sources.inventory(source_id),
            }
        except (KeyError, OSError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="Data source is unavailable") from exc

    @application.get("/v1/data-sources/{source_id}/audio")
    def stream_data_source_audio(source_id: str, path: Annotated[str, Query()]):
        try:
            source = data_sources.get(source_id)
            ensure_allowed_data_path(source["path"])
            resolved = data_sources.resolve_audio(source_id, path)
            media_type = audio_media_type(resolved.suffix)
            return FileResponse(
                resolved,
                media_type=media_type,
                filename=resolved.name,
                headers={"Accept-Ranges": "bytes"},
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Data source is unavailable") from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @application.post("/v1/playback/retain")
    async def retain_playback(audio_file: Annotated[UploadFile, File()]):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            token = playback.retain(path)
            return {"status": "RETAINED", "playbackToken": token}

    @application.get("/v1/playback/{token}")
    def serve_playback(token: str):
        try:
            path = playback.resolve(token)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Playback is expired or missing") from exc
        return FileResponse(
            path,
            media_type=audio_media_type(path.suffix),
            headers={"Accept-Ranges": "bytes"},
        )

    @application.post("/v1/data-sources")
    def add_data_source(payload: Annotated[dict[str, Any], Body()]):
        raw_path = str(payload.get("path", "")).strip()
        if not raw_path:
            raise HTTPException(status_code=422, detail="path is required")
        speaker_pattern = str(payload.get("speakerIdPattern") or "").strip()
        try:
            allowed_path = ensure_allowed_data_path(raw_path)
            source = data_sources.add(
                str(payload.get("name", "")),
                allowed_path,
                str(payload.get("sourceType", "")),
                speaker_id_pattern=speaker_pattern or None,
                folder_layout=payload.get("folderLayout"),
            )
        except (OSError, ValueError, sqlite3.DatabaseError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"status": "ADDED", "source": source}

    @application.get("/v1/data-sources/preview-speakers")
    def preview_data_source_speakers(
        path: Annotated[str, Query()],
        pattern: Annotated[str, Query()] = "",
        layout: Annotated[str, Query()] = "auto",
    ) -> dict[str, Any]:
        try:
            allowed_path = ensure_allowed_data_path(path)
            requested_layout = str(layout or "auto").strip().lower()
            if requested_layout not in {"flat", "gsm", "auto"}:
                raise ValueError("layout must be one of: flat, gsm, auto")
            detection: dict[str, Any] | None = None
            if requested_layout == "auto":
                detection = detect_folder_layout(allowed_path)
                requested_layout = str(detection["layout"])
            if requested_layout == "gsm":
                runtime = services()
                enrollment_config = state.config.enrollment
                phones, warnings = gsm_inventory(
                    allowed_path,
                    preprocessor=runtime.enrollment.preprocessor,
                    vad=runtime.enrollment.vad,
                    use_channel_sides=enrollment_config.gsm_use_channel_sides,
                    extract_roles=enrollment_config.gsm_extract_roles,
                )
                if enrollment_config.gsm_use_channel_sides:
                    speakers = [
                        {
                            "speakerId": f"{item['phone']}_left_{item['leftRole']}",
                            "fileCount": item["validCount"],
                        }
                        for item in phones
                    ] + [
                        {
                            "speakerId": f"{item['phone']}_right_{item['rightRole']}",
                            "fileCount": item["validCount"],
                        }
                        for item in phones
                    ]
                else:
                    speakers = [
                        {
                            "speakerId": f"{item['phone']}_{role}",
                            "fileCount": item["validCount"],
                        }
                        for item in phones
                        for role in item.get("extractedRoles", [])
                    ]
                return {
                    "path": str(allowed_path),
                    "speakerIdPattern": pattern,
                    "layout": "gsm",
                    "detection": detection,
                    "phones": phones,
                    "warnings": warnings,
                    "speakers": speakers,
                    "ignoredFolders": [],
                }
            compiled = compile_speaker_pattern(pattern or None)
            groups, ignored = collect_speakers(allowed_path, compiled)
        except (OSError, SpeakerRecognitionError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "path": str(allowed_path),
            "speakerIdPattern": pattern,
            "layout": "flat",
            "detection": detection,
            "speakers": [
                {"speakerId": speaker_id, "fileCount": len(files)}
                for speaker_id, files in sorted(groups.items())
            ],
            "ignoredFolders": ignored,
        }

    @application.post("/v1/data-sources/select-path")
    def select_data_source_path(payload: Annotated[dict[str, Any], Body()]):
        if not state.config.api.allow_local_file_dialog:
            raise HTTPException(status_code=403, detail="Local file dialog is disabled")
        try:
            selected_path = select_local_path(
                str(payload.get("sourceType", "folder")),
                str(payload.get("currentPath", "")),
            )
            if selected_path is not None:
                selected_path = ensure_allowed_data_path(selected_path)
        except (OSError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "status": "SELECTED" if selected_path is not None else "CANCELLED",
            "path": str(selected_path) if selected_path is not None else None,
        }

    @application.get("/v1/data-sources/browse")
    def browse_data_source_paths(
        sourceType: Annotated[str, Query()] = "folder",
        path: Annotated[str, Query()] = "",
    ) -> dict[str, Any]:
        if sourceType not in {"folder", "database"}:
            raise HTTPException(status_code=422, detail="sourceType must be 'folder' or 'database'")
        roots = [item.expanduser().resolve() for item in state.config.api.allowed_data_roots]

        def entry(item: Path) -> dict[str, str]:
            return {"name": item.name or str(item), "path": str(item)}

        if not path.strip():
            return {
                "sourceType": sourceType,
                "path": None,
                "parent": None,
                "directories": [entry(root) for root in roots],
                "files": [],
            }
        target = Path(path).expanduser().resolve()
        if not any(target == root or target.is_relative_to(root) for root in roots):
            raise HTTPException(
                status_code=422,
                detail="Data source path is outside api.allowed_data_roots",
            )
        if not target.is_dir():
            raise HTTPException(status_code=422, detail=f"Directory does not exist: {target}")
        try:
            children = sorted(target.iterdir(), key=lambda item: item.name.lower())
        except OSError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        directories = [
            entry(child)
            for child in children
            if child.is_dir() and not child.is_symlink() and not child.name.startswith(".")
        ]
        files = (
            [
                entry(child)
                for child in children
                if child.is_file()
                and not child.is_symlink()
                and child.suffix.lower() in {".db", ".sqlite", ".sqlite3"}
            ]
            if sourceType == "database"
            else []
        )
        parent = None
        if all(target != root for root in roots):
            above = target.parent
            if any(above == root or above.is_relative_to(root) for root in roots):
                parent = str(above)
        return {
            "sourceType": sourceType,
            "path": str(target),
            "parent": parent,
            "directories": directories,
            "files": files,
        }

    @application.patch("/v1/data-sources/{source_id}")
    def update_data_source(source_id: str, payload: Annotated[dict[str, Any], Body()]):
        try:
            raw_path = payload.get("path")
            if raw_path is not None and not str(raw_path).strip():
                raise ValueError("path cannot be empty")
            allowed_path = (
                ensure_allowed_data_path(str(raw_path).strip()) if raw_path is not None else None
            )
            raw_pattern = payload.get("speakerIdPattern")
            pattern_changed = "speakerIdPattern" in payload
            source = data_sources.update(
                source_id,
                name=payload.get("name"),
                path=(allowed_path),
                source_type=payload.get("sourceType"),
                enabled=payload.get("enabled"),
                refresh=bool(payload.get("refresh", False)),
                speaker_id_pattern=(
                    str(raw_pattern).strip() or None if raw_pattern is not None else None
                ),
                pattern_changed=pattern_changed,
                folder_layout=payload.get("folderLayout"),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Data source was not found") from exc
        except (OSError, ValueError, sqlite3.DatabaseError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"status": "UPDATED", "source": source}

    @application.delete("/v1/data-sources/{source_id}")
    def delete_data_source(source_id: str):
        try:
            data_sources.delete(source_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Data source was not found") from exc
        return {"status": "DELETED"}

    @application.get("/v1/config")
    def get_configuration():
        return {
            "status": "ACTIVE",
            "config": state.config.model_dump(mode="json"),
        }

    @application.post("/v1/config/validate")
    def validate_configuration(payload: Annotated[dict[str, Any], Body()]):
        config_value = validated_config(payload)
        return {
            "status": "VALID",
            "config": config_value.model_dump(mode="json"),
        }

    @application.post("/v1/config/apply")
    def apply_configuration(payload: Annotated[dict[str, Any], Body()]):
        config_value = validated_runtime_config(payload)
        previous_model = state.services.embedder.model_key if state.services is not None else None
        runtime = state.apply(config_value)
        profile_count = len(runtime.repository.list_profiles(runtime.embedder.model_key))
        return {
            "status": "APPLIED",
            "transaction": {"runtime": "COMMITTED", "configurationFile": "NOT_REQUESTED"},
            "components": {
                "embedding": runtime.embedder.model_key,
                "device": getattr(runtime.embedder, "device", "cpu"),
                "search": config_value.search.backend,
                "database": str(config_value.paths.database),
            },
            "modelChanged": previous_model is not None
            and previous_model != runtime.embedder.model_key,
            "profileCount": profile_count,
            "requiresEnrollment": profile_count == 0,
            "config": config_value.model_dump(mode="json"),
        }

    @application.post("/v1/config/save")
    def save_configuration(payload: Annotated[dict[str, Any], Body()]):
        config_value = validated_runtime_config(payload)
        previous_model = state.services.embedder.model_key if state.services is not None else None
        destination = Path(".gui-local.json")
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(".json.tmp")
        try:
            with temporary.open("w", encoding="utf-8", newline="\n") as handle:
                json.dump(
                    config_value.model_dump(mode="json"),
                    handle,
                    ensure_ascii=False,
                    indent=2,
                )
                handle.write("\n")
            runtime = state.apply(config_value)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
        try:
            temporary.replace(destination)
        except OSError as exc:
            raise HTTPException(
                status_code=500,
                detail={
                    "message": str(exc),
                    "transaction": {
                        "runtime": "COMMITTED",
                        "configurationFile": "FAILED",
                    },
                },
            ) from exc
        return {
            "status": "SAVED_AND_APPLIED",
            "transaction": {"runtime": "COMMITTED", "configurationFile": "COMMITTED"},
            "path": str(destination),
            "modelChanged": previous_model is not None
            and previous_model != runtime.embedder.model_key,
            "config": config_value.model_dump(mode="json"),
        }

    @application.get("/health")
    def health():
        payload: dict[str, Any] = {"status": "alive"}
        if data_sources.warning:
            payload["warnings"] = [{"component": "dataSources", "detail": data_sources.warning}]
        return payload

    @application.get("/v1/version")
    def version_information():
        runtime = services()
        current = state.config

        def resolved(preference: str) -> str:
            try:
                return str(resolve_device(preference))  # type: ignore[arg-type]
            except Exception:
                return "unavailable"

        def component_device(component: Any, preference: str) -> str:
            device = getattr(component, "device", None)
            return str(device) if device else resolved(preference)

        def optional_device(enabled: bool, component: Any, preference: str) -> str:
            if not enabled or component is None:
                return "disabled"
            return component_device(component, preference)

        return {
            "application": __version__,
            "algorithms": ALGORITHM_VERSIONS,
            "runtime": {
                "embedding": runtime.embedder.model_key,
                "search": f"{current.search.backend}:{current.search.metric}",
                "vad": current.vad.provider if current.vad.enabled else "disabled",
                "diarization": (
                    current.diarization.provider if current.diarization.enabled else "disabled"
                ),
                "emotion": (
                    runtime.emotion.model_key if runtime.emotion is not None else "disabled"
                ),
                "transcription": (
                    current.stt.model if runtime.transcription is not None else "disabled"
                ),
            },
            "resources": {
                "cpuBudget": detect_cpu_budget(),
                "memoryBudgetMb": detect_memory_budget_mb(),
                "threadBudget": (
                    current.api.thread_budget
                    if current.api.thread_budget is not None
                    else detect_thread_budget()
                ),
            },
            "devices": {
                "app": resolved(current.app.device),
                "embedding": component_device(runtime.embedder, current.embedding.device),
                "vad": (f"{current.vad.provider} (cpu)" if current.vad.enabled else "disabled"),
                "diarization": (
                    current.diarization.provider if current.diarization.enabled else "disabled"
                ),
                "emotion": optional_device(
                    current.emotion.enabled, runtime.emotion, current.emotion.device
                ),
                "transcription": optional_device(
                    current.stt.enabled,
                    getattr(runtime.transcription, "engine", None),
                    current.stt.device,
                ),
            },
        }

    @application.get("/ready")
    def ready():
        try:
            runtime = services()
            runtime.repository.db.connection.execute("SELECT 1").fetchone()
            current = state.config
            if current.vad.enabled:
                runtime.pipeline.vad.warm_up()
            if current.diarization.enabled:
                runtime.pipeline.diarizer.warm_up()
            if runtime.emotion is not None:
                runtime.emotion.analyzer.warm_up()
            return {
                "status": "ready",
                "components": {
                    "database": "ready",
                    "embedding": runtime.embedder.model_key,
                    "device": getattr(runtime.embedder, "device", "cpu"),
                    "search": current.search.backend,
                    "emotion": (
                        runtime.emotion.model_key if runtime.emotion is not None else "disabled"
                    ),
                    "stt": current.stt.model if runtime.transcription is not None else "disabled",
                },
            }
        except Exception as exc:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "detail": str(exc)},
            )

    @application.get("/v1/speakers")
    def list_speakers(
        includeInactive: Annotated[bool, Query()] = False,
    ):
        runtime = services()
        rows = runtime.repository.list_speakers(include_inactive=includeInactive)
        stats = runtime.repository.list_speaker_model_stats()
        current_fingerprint = compute_fingerprint(extract_extraction_config(runtime.config))
        speakers = []
        for row in rows:
            item = serialize(row)
            item["models"] = [
                {
                    "modelKey": entry["model_key"],
                    "dimension": entry["dimension"],
                    "profileCount": entry["profile_count"],
                    "referenceCount": entry["reference_count"],
                }
                for entry in stats.get(row["external_id"], [])
            ]
            speaker_fingerprints = set()
            for ref in runtime.repository.list_references(
                runtime.embedder.model_key, row["external_id"], active_only=True
            ):
                if ref.config_fingerprint:
                    speaker_fingerprints.add(ref.config_fingerprint)
            has_mismatch = bool(
                speaker_fingerprints and speaker_fingerprints - {current_fingerprint}
            )
            item["configMismatch"] = has_mismatch
            speakers.append(item)
        return {"speakers": speakers}

    @application.get("/v1/speakers/config-status")
    def config_status():
        """Return current extraction config and mismatch summary."""
        runtime = services()
        fingerprint = current_extraction_fingerprint(runtime.config)
        mismatched_speakers = mismatched_speaker_ids(
            runtime.repository, runtime.embedder.model_key, fingerprint
        )
        return {
            "currentConfig": extract_extraction_config(runtime.config),
            "currentFingerprint": fingerprint,
            "mismatchedSpeakerCount": len(mismatched_speakers),
            "mismatchedSpeakerIds": mismatched_speakers,
        }

    @application.get("/v1/coherence")
    def coherence_report(
        checks: Annotated[str | None, Query()] = None,
        minActiveReferences: Annotated[int, Query(ge=1)] = 2,
    ):
        """Shared catalog-coherence report.

        Consumed by the library management UI and by simple one-off queries,
        so both always see the same health data.
        """
        runtime = services()
        selected: set[str] | None = None
        if checks:
            selected = {name.strip() for name in checks.split(",") if name.strip()}
            unknown = selected - ALL_CHECKS
            if unknown:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unknown coherence check(s): {', '.join(sorted(unknown))}",
                )
        return build_coherence_report(
            runtime.repository,
            runtime.search,
            runtime.config,
            model_key=runtime.embedder.model_key,
            checks=selected,
            min_active_references=minActiveReferences,
        )

    @application.get("/v1/embedding-models")
    def embedding_models():
        return {"models": known_embedding_models()}

    @application.post("/v1/speakers/bulk")
    def bulk_speakers(payload: Annotated[dict[str, Any], Body()]):
        action = str(payload.get("action", ""))
        if action not in ("delete", "restore"):
            raise HTTPException(status_code=422, detail="action must be delete or restore")
        speaker_ids = payload.get("speakerIds")
        if not isinstance(speaker_ids, list) or not speaker_ids:
            raise HTTPException(status_code=422, detail="speakerIds must be a non-empty list")
        speaker_ids = [str(item) for item in speaker_ids]
        runtime = services()
        repository = runtime.repository
        known = {row["external_id"] for row in repository.list_speakers(include_inactive=True)}
        missing = [item for item in speaker_ids if item not in known]
        if missing:
            raise HTTPException(
                status_code=404, detail=f"Unknown speaker ids: {', '.join(missing)}"
            )
        changed = repository.set_speakers_active(speaker_ids, active=action == "restore")
        runtime.enrollment.rebuild_search_index()
        return {
            "status": "DELETED" if action == "delete" else "RESTORED",
            "changed": serialize(changed),
            "unchanged": [item for item in speaker_ids if item not in changed],
        }

    @application.post("/v1/speakers/merge")
    def merge_speakers(payload: Annotated[dict[str, Any], Body()]):
        source_id = str(payload.get("sourceId", "")).strip()
        target_id = str(payload.get("targetId", "")).strip()
        if not source_id or not target_id:
            raise HTTPException(status_code=422, detail="sourceId and targetId are required")
        runtime = services()
        repository = runtime.repository
        try:
            summary = repository.merge_speakers(source_id, target_id)
        except SpeakerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            for model_key in summary["model_keys"]:
                repository.select_active_references(
                    target_id,
                    model_key,
                    limit=runtime.enrollment.config.max_active_references,
                    quality_weight=(runtime.enrollment.config.quality_selection_weight),
                    diversity_weight=(runtime.enrollment.config.diversity_selection_weight),
                )
        except SpeakerNotFoundError:
            pass
        runtime.enrollment.rebuild_search_index()
        profile = None
        with suppress(SpeakerNotFoundError):
            profile = repository.get_profile(target_id, runtime.embedder.model_key)
        return {
            "status": "MERGED",
            "targetId": target_id,
            "summary": serialize(summary),
            "activeReferenceCount": profile.reference_count if profile else 0,
        }

    @application.get("/v1/speakers/duplicates")
    def speaker_duplicates():
        """Cross-check the catalog for near-identical speakers (merge support).

        Thin wrapper over the shared coherence report: the library Bütünlük
        tab and simple queries consume the same duplicates check from
        ``/v1/coherence``.
        """
        runtime = services()
        report = build_coherence_report(
            runtime.repository,
            runtime.search,
            runtime.config,
            model_key=runtime.embedder.model_key,
            checks={"duplicates"},
        )
        return report["checks"]["duplicates"]

    @application.post("/v1/speakers/duplicates/auto-merge")
    def speaker_duplicates_auto_merge(payload: Annotated[dict[str, Any], Body()]):
        """Merge every duplicate cluster (or only the requested canonical ids)."""
        management = state.config.speaker_management
        runtime = services()
        if not management.dedup_enabled or not state.config.search.enabled:
            raise HTTPException(status_code=503, detail="Duplicate detection is disabled")
        requested = {
            str(item).strip() for item in payload.get("canonicalIds", []) if str(item).strip()
        }
        profiles = runtime.repository.list_profiles(runtime.embedder.model_key)
        references = runtime.repository.list_references(runtime.embedder.model_key)
        clusters, _suggestions = detect_duplicates(profiles, references, runtime.search, management)
        selected = [c for c in clusters if not requested or c.canonical_id in requested]
        if not selected:
            return {
                "status": "NO_DUPLICATES",
                "clusterCount": 0,
                "movedReferenceCount": 0,
                "mergedClusters": [],
            }
        merged: list[dict] = []
        total_moved = 0
        for cluster in selected:
            try:
                summary = merge_cluster(
                    runtime.repository,
                    cluster,
                    max_active_references=runtime.enrollment.config.max_active_references,
                    quality_weight=runtime.enrollment.config.quality_selection_weight,
                    diversity_weight=runtime.enrollment.config.diversity_selection_weight,
                )
            except SpeakerNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            merged.append(summary)
            total_moved += summary["movedReferenceCount"]
        runtime.enrollment.rebuild_search_index()
        return {
            "status": "MERGED",
            "clusterCount": len(merged),
            "movedReferenceCount": total_moved,
            "mergedClusters": merged,
        }

    @application.patch("/v1/speakers/{speaker_id}")
    def rename_speaker(speaker_id: str, payload: Annotated[dict[str, Any], Body()]):
        if "displayName" not in payload:
            raise HTTPException(status_code=422, detail="displayName is required")
        display_name = payload.get("displayName")
        if display_name is not None and not str(display_name).strip():
            raise HTTPException(status_code=422, detail="displayName cannot be empty")
        try:
            speaker = services().repository.update_display_name(
                speaker_id,
                str(display_name).strip() if display_name is not None else None,
            )
        except SpeakerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"status": "UPDATED", "speaker": serialize(speaker)}

    @application.post("/v1/speakers/{speaker_id}/restore", status_code=204)
    def restore_speaker(speaker_id: str):
        runtime = services()
        try:
            runtime.repository.restore_speaker(speaker_id)
        except SpeakerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        runtime.enrollment.rebuild_search_index()
        return None

    @application.get("/v1/speakers/{speaker_id}/references")
    def list_speaker_references(speaker_id: str):
        runtime = services()
        references = runtime.repository.list_references(
            runtime.embedder.model_key, speaker_id, active_only=False
        )
        return {"references": [serialize_reference(item) for item in references]}

    @application.delete("/v1/speakers/{speaker_id}/references/{reference_id}")
    def delete_speaker_reference(speaker_id: str, reference_id: int):
        try:
            summary = services().enrollment.remove_reference(speaker_id, reference_id)
        except EnrollmentValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except SpeakerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"status": "DELETED", **summary}

    @application.post("/v1/enrollment")
    async def enroll(
        speaker_id: Annotated[str, Form()],
        audio_files: Annotated[list[UploadFile], File()],
        display_name: Annotated[str | None, Form()] = None,
        mode: Annotated[Literal["existing", "newPerson"], Form()] = "existing",
    ):
        paths = [await save_upload(upload) for upload in audio_files]
        try:
            effective_display = display_name
            if mode == "newPerson":
                label = (display_name or speaker_id).strip()
                if not label:
                    raise HTTPException(
                        status_code=422,
                        detail="A display name or speaker id is required in newPerson mode",
                    )
                repository = services().repository
                external_id = generate_unique_speaker_id(label, repository.has_speaker)
                result = services().enrollment.enroll(external_id, paths, label)
                return serialize({**asdict(result), "generatedId": True})
            result = services().enrollment.enroll(speaker_id, paths, effective_display)
            return serialize(result)
        finally:
            for path in paths:
                path.unlink(missing_ok=True)

    @application.post("/v1/enrollment/batch")
    async def enroll_batch_endpoint(
        source_type: Annotated[Literal["directory", "manifest", "external_mapping"], Form()],
        audio_files: Annotated[list[UploadFile], File()],
        relative_paths: Annotated[list[str], Form()],
        manifest_file: Annotated[UploadFile | None, File()] = None,
        mapping_file: Annotated[UploadFile | None, File()] = None,
        fixed_channel_index: Annotated[int | None, Form()] = None,
    ):
        if len(audio_files) != len(relative_paths):
            raise EnrollmentValidationError(
                "audio_files and relative_paths must contain the same number of items"
            )
        handle = job_manager.begin(
            "enroll",
            len(audio_files),
            "Yüklemeler hazırlanıyor…",
            phase="upload",
            controllable=True,
        )
        try:
            return await _run_batch_enrollment(
                source_type,
                audio_files,
                relative_paths,
                manifest_file,
                mapping_file,
                fixed_channel_index,
                handle,
            )
        except Exception as exc:
            handle.fail(str(exc))
            raise
        finally:
            job_manager.finish()

    async def _run_batch_enrollment(
        source_type: str,
        audio_files: list[UploadFile],
        relative_paths: list[str],
        manifest_file: UploadFile | None,
        mapping_file: UploadFile | None,
        fixed_channel_index: int | None,
        handle: Any,
    ):
        with tempfile.TemporaryDirectory(prefix="speaker-batch-upload-") as temporary:
            root = Path(temporary)
            seen_paths: set[Path] = set()
            for index, (upload, relative_path) in enumerate(
                zip(audio_files, relative_paths, strict=True), start=1
            ):
                handle.update(done=index - 1, current=relative_path, phase="upload")
                destination = batch_upload_destination(root, relative_path)
                if destination in seen_paths:
                    raise EnrollmentValidationError(
                        f"Duplicate batch upload relative path: {relative_path}"
                    )
                seen_paths.add(destination)
                await save_batch_upload(upload, root, relative_path)
            handle.update(done=len(audio_files), phase="upload")

            if source_type == "directory":
                entries = entries_from_directory(root, fixed_channel_index)
                source = "directory-upload"
            else:
                if manifest_file is None:
                    raise EnrollmentValidationError(
                        "manifest_file is required when source_type is manifest"
                    )
                manifest_path = root / "batch-enrollment.csv"
                manifest_payload = await manifest_file.read()
                if len(manifest_payload) > state.config.api.max_upload_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail="Uploaded manifest exceeds max_upload_bytes",
                    )
                manifest_path.write_bytes(manifest_payload)
                if source_type == "external_mapping":
                    if mapping_file is None:
                        raise EnrollmentValidationError(
                            "mapping_file is required for external_mapping source_type"
                        )
                    mapping_path = root / "batch-identity-mapping.csv"
                    mapping_payload = await mapping_file.read()
                    if len(mapping_payload) > state.config.api.max_upload_bytes:
                        raise HTTPException(
                            status_code=413,
                            detail="Uploaded mapping exceeds max_upload_bytes",
                        )
                    mapping_path.write_bytes(mapping_payload)
                    entries = entries_from_external_mapping(manifest_path, mapping_path)
                else:
                    entries = entries_from_manifest(manifest_path, fixed_channel_index)
                resolved_root = root.resolve()
                if any(
                    resolved_root not in audio_path.resolve().parents
                    for entry in entries
                    for audio_path in entry.files
                ):
                    raise EnrollmentValidationError(
                        "Manifest audio paths must stay within the selected upload directory"
                    )
                source = manifest_file.filename or "manifest-upload"

            handle.update(done=0, total=len(entries), current="Kayıt başlatılıyor…", phase="enroll")
            runtime = services()
            result = await run_in_threadpool(
                enroll_batch,
                runtime.enrollment,
                entries,
                source,
                progress_cb=partial(_checkpoint_advance, handle),
            )
            return serialize(result)

    @application.post("/v1/enrollment/recording")
    async def enroll_recording_endpoint(
        audio_file: Annotated[UploadFile, File()],
        recording_id: Annotated[str | None, Form()] = None,
        display_name: Annotated[str | None, Form()] = None,
    ):
        """Register every diarized speaker of one recording under recording-derived ids.

        Splitting is controlled by ``enrollment.register_recordings_split``;
        a multi-speaker recording registers ``544111_s1``, ``544111_s2`` ...,
        a single-speaker recording registers as ``544111``.
        """
        handle = job_manager.begin(
            "enroll", 1, "Kayıt işleniyor…", phase="enroll", controllable=True
        )
        try:
            async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
                effective_id = (recording_id or "").strip() or Path(audio_file.filename or "").stem
                if not effective_id:
                    raise HTTPException(status_code=422, detail="recording_id is required")
                result = services().enrollment.enroll_recording(
                    effective_id, path, display_name=display_name
                )
                return serialize(result)
        except (EnrollmentValidationError, SpeakerRecognitionError) as exc:
            handle.fail(str(exc))
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        finally:
            job_manager.finish()

    @application.post("/v1/enrollment/gsm-analyze")
    def gsm_analyze_endpoint(payload: Annotated[dict[str, Any], Body()]):
        """Categorize GSM recordings (channel sides or filename direction terms)."""
        try:
            directory = ensure_allowed_data_path(str(payload.get("directory", "")))
            enrollment_config = state.config.enrollment
            if enrollment_config.gsm_use_channel_sides:
                report = analyze_gsm_folder(
                    directory,
                    preprocessor=services().enrollment.preprocessor,
                    vad=services().enrollment.vad,
                    max_correlation=enrollment_config.gsm_max_correlation,
                    min_energy=enrollment_config.gsm_min_channel_energy,
                )
            else:
                report = analyze_named_gsm_folder(directory)
            csv_output: Path | None = None
            raw_output = str(payload.get("csvOutput", "") or "").strip()
            if raw_output:
                csv_output = write_gsm_csv_report(report, ensure_allowed_data_path(raw_output))
            else:
                default_csv = Path("reports/gsm-analysis.csv")
                default_csv.parent.mkdir(parents=True, exist_ok=True)
                csv_output = write_gsm_csv_report(report, default_csv)
            return serialize(
                {
                    "csv_output": str(csv_output),
                    **serialize_gsm_report(report),
                }
            )
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @application.post("/v1/enrollment/gsm-enroll")
    def gsm_enroll_endpoint(payload: Annotated[dict[str, Any], Body()]):
        """Enroll customer/call-center or diarized speakers from a GSM folder."""
        handle = job_manager.begin(
            "enroll", 0, "GSM klasörü taranıyor…", phase="enroll", controllable=True
        )
        try:
            directory = ensure_allowed_data_path(str(payload.get("directory", "")))
            enrollment_config = state.config.enrollment
            runtime = services()
            split = bool(payload.get("split", False))
            selected_phones = {str(item) for item in payload.get("phoneNumbers", []) if str(item)}
            if split:
                reports = register_gsm_recordings_split(
                    directory,
                    runtime.enrollment,
                    selected_phones=selected_phones or None,
                    progress_cb=partial(_checkpoint_update, handle),
                )
                return serialize(reports)
            entries = entries_from_gsm_directory(
                directory,
                preprocessor=runtime.enrollment.preprocessor,
                vad=runtime.enrollment.vad,
                use_channel_sides=enrollment_config.gsm_use_channel_sides,
                extract_roles=enrollment_config.gsm_extract_roles,
                max_correlation=enrollment_config.gsm_max_correlation,
                min_energy=enrollment_config.gsm_min_channel_energy,
                customer_label=enrollment_config.gsm_customer_label,
                cc_label=enrollment_config.gsm_cc_label,
            )
            entries = filter_entries_by_phones(entries, selected_phones)
            if not entries:
                raise ValueError("No phone number selection matches enrollable speakers")
            handle.update(done=0, total=len(entries), current="Kayıt başlatılıyor…", phase="enroll")
            return serialize(
                enroll_batch(
                    runtime.enrollment,
                    entries,
                    directory,
                    progress_cb=partial(_checkpoint_advance, handle),
                )
            )
        except (EnrollmentValidationError, OSError, ValueError) as exc:
            handle.fail(str(exc))
            raise HTTPException(status_code=422, detail=str(exc)) from exc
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
        if snapshot["state"] != "running":
            raise HTTPException(status_code=409, detail=f"Cannot pause a {snapshot['state']} job")
        job_manager.pause()
        return job_manager.snapshot()

    @application.post("/v1/jobs/resume")
    def resume_job():
        snapshot = job_manager.snapshot()
        if snapshot is None:
            raise HTTPException(status_code=409, detail="No active job to resume")
        if snapshot["state"] != "paused":
            raise HTTPException(status_code=409, detail=f"Cannot resume a {snapshot['state']} job")
        job_manager.resume()
        return job_manager.snapshot()

    @application.post("/v1/jobs/stop")
    def stop_job():
        snapshot = job_manager.snapshot()
        if snapshot is None:
            raise HTTPException(status_code=409, detail="No active job to stop")
        job_manager.stop()
        return job_manager.snapshot()

    @application.get("/v1/jobs/{job_id}")
    def job_detail(job_id: str):
        snapshot = job_store.get(job_id)
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return snapshot

    @application.delete("/v1/speakers/{speaker_id}", status_code=204)
    def delete_speaker(speaker_id: str):
        runtime = services()
        runtime.repository.delete_speaker(speaker_id)
        runtime.enrollment.rebuild_search_index()
        return None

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
            return _run_inference(
                InferenceRequest(
                    operation="embed",
                    path=str(path),
                    include_embedding=include_embedding,
                )
            )

    @application.post("/v1/verify")
    async def verify(
        speaker_id: Annotated[str, Form()],
        audio_file: Annotated[UploadFile, File()],
        metric: Annotated[Literal["cosine", "l2", "hamming", "hybrid"] | None, Form()] = None,
    ):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            payload = _run_inference(
                InferenceRequest(
                    operation="verify",
                    path=str(path),
                    speaker_id=speaker_id,
                    metric=metric,
                )
            )
            return with_playback(payload, path)

    @application.post("/v1/identify")
    async def identify(
        audio_file: Annotated[UploadFile, File()],
        metric: Annotated[Literal["cosine", "l2", "hamming", "hybrid"] | None, Form()] = None,
        all_metrics: Annotated[bool, Form()] = False,
    ):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            payload = _run_inference(
                InferenceRequest(
                    operation="identify_metrics" if all_metrics else "identify",
                    path=str(path),
                    metric=metric,
                )
            )
            return with_playback(payload, path)

    @application.post("/v1/diarize")
    async def diarize(audio_file: Annotated[UploadFile, File()]):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            payload = _run_inference(InferenceRequest(operation="diarize", path=str(path)))
            return with_playback(payload, path)

    @application.post("/v1/process")
    async def process(
        audio_file: Annotated[UploadFile, File()],
        metric: Annotated[Literal["cosine", "l2", "hamming", "hybrid"] | None, Form()] = None,
    ):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            payload = _run_inference(
                InferenceRequest(operation="process", path=str(path), metric=metric)
            )
            return with_playback(payload, path)

    @application.post("/v1/process/enroll")
    def enroll_detected_speaker(payload: Annotated[dict[str, Any], Body()]):
        """Save one detected multi-speaker analysis speaker into the catalog.

        ``source`` points at the analyzed audio: a retained single-file upload
        (``{token}``), a retained folder-batch row (``{token, path}``) or an
        already-validated absolute server path inside the enrollment audio store
        or a registered folder source (``{path}``). The analysis pipeline is
        re-run deterministically and the matching speaker's clips are enrolled
        either as a brand-new person (``mode=newPerson``, auto id) or into an
        existing catalog entry (``mode=existing`` — the merge-into-person
        action, which adds references without deleting anything).
        """
        source = payload.get("source")
        if not isinstance(source, dict):
            raise HTTPException(status_code=422, detail="source gerekli")
        speaker_label = str(payload.get("speakerLabel") or "").strip()
        if not speaker_label:
            raise HTTPException(status_code=422, detail="speakerLabel gerekli")
        mode = str(payload.get("mode") or "").strip()
        if mode not in ("newPerson", "existing"):
            raise HTTPException(status_code=422, detail="mode, newPerson veya existing olmalı")
        runtime = services()
        path = resolve_process_source(source)
        try:
            extracted = runtime.pipeline.detected_speaker_clips(path, speaker_label)
        except KeyError:
            raise HTTPException(
                status_code=422,
                detail=f"Analizde '{speaker_label}' etiketli konuşmacı bulunamadı. "
                "Sonuç eskiyse analizi yeniden çalıştırın.",
            ) from None
        except NoSpeechDetectedError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        clips = extracted["clips"]
        if not clips:
            raise HTTPException(status_code=422, detail="Seçili konuşmacı için ses segmenti yok")
        sample_rate = extracted["sample_rate"]
        display_name = str(payload.get("displayName") or "").strip() or None
        generated = False
        speaker_id = ""
        try:
            with tempfile.TemporaryDirectory(prefix="sesatlas-enroll-") as temporary:
                # Concatenate the speaker's segments into a single record so the
                # enrollment VAD slices the whole utterance into proper
                # multi-reference windows, and the standard per-record and total
                # speech minimums produce clear validation messages.
                clip_paths: list[Path] = [Path(temporary) / "speaker.wav"]
                sf.write(
                    clip_paths[0],
                    np.concatenate([np.asarray(samples, dtype=np.float32) for samples in clips]),
                    sample_rate,
                )
                if mode == "existing":
                    speaker_id = str(payload.get("speakerId") or "").strip()
                    if not speaker_id:
                        raise HTTPException(
                            status_code=422, detail="existing modunda speakerId gerekli"
                        )
                    if not runtime.repository.has_speaker(speaker_id):
                        raise HTTPException(
                            status_code=404, detail=f"Kayıtlı konuşmacı bulunamadı: {speaker_id}"
                        )
                    result = runtime.enrollment.enroll(
                        speaker_id,
                        clip_paths,
                        display_name,
                        apply_hard_filter=False,
                    )
                else:
                    label = display_name or speaker_label
                    speaker_id = generate_unique_speaker_id(label, runtime.repository.has_speaker)
                    result = runtime.enrollment.enroll(
                        speaker_id, clip_paths, label, apply_hard_filter=False
                    )
                    generated = True
        except EnrollmentValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        response = serialize(asdict(result))
        response["generatedId"] = generated
        response["clipCount"] = len(clips)
        return response

    @application.post("/v1/emotion")
    async def analyze_emotion(audio_file: Annotated[UploadFile, File()]):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            payload = _run_inference(InferenceRequest(operation="emotion", path=str(path)))
            return with_playback(payload, path)

    @application.post("/v1/transcribe")
    async def transcribe(audio_file: Annotated[UploadFile, File()]):
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            payload = _run_inference(
                InferenceRequest(
                    operation="transcribe",
                    path=str(path),
                    filename=audio_file.filename or "audio",
                )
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
                    runtime = services()
                    if runtime.emotion is None:
                        continue
                    path = handler.window_path(pcm)
                    result = await run_in_threadpool(
                        partial(runtime.emotion.analyze_audio, path, channel_mode="split_channels")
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
                        runtime = services()
                        if emotion_active and runtime.emotion is not None:
                            result, final_emotion = await run_in_threadpool(
                                handler.process_with_emotion,
                                runtime.pipeline,
                                runtime.emotion,
                                metric,
                            )
                            await send_json(
                                {"type": "result", **processing_payload(result, final_emotion)}
                            )
                        else:
                            result = await run_in_threadpool(
                                handler.process, runtime.pipeline, metric
                            )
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

    @application.post("/v1/index/rebuild")
    def rebuild_index():
        runtime = services()
        runtime.enrollment.rebuild_search_index()
        profiles = runtime.repository.list_profiles(runtime.embedder.model_key)
        references = runtime.repository.list_references(runtime.embedder.model_key)
        return {
            "status": "REBUILT",
            "modelKey": runtime.embedder.model_key,
            "vectorCount": len(profiles),
            "referenceVectorCount": len(references) if references else len(profiles),
            "catalogRevision": runtime.repository.catalog_revision,
        }

    return application


logging.basicConfig(level=os.getenv("SPEAKER_LOG_LEVEL", "INFO"))
app = create_app()
