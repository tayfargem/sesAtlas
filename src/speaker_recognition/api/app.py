import asyncio
import csv
import json
import logging
import os
import sqlite3
import tempfile
import uuid
from contextlib import asynccontextmanager, contextmanager, suppress
from contextvars import ContextVar
from dataclasses import asdict, is_dataclass
from functools import partial
from importlib.resources import files
from pathlib import Path, PurePosixPath
from threading import RLock
from typing import Annotated, Any, Literal, cast

import numpy as np
import soundfile as sf
import yaml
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
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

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
from speaker_recognition.config.fingerprint import compute_fingerprint, extract_extraction_config
from speaker_recognition.config.models import MatchingMetric
from speaker_recognition.data_sources import (
    DataSourceRegistry,
    collect_speakers,
    compile_speaker_pattern,
    database_inventory,
    detect_folder_layout,
    folder_inventory,
    inspect_source,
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
    serialize_gsm_report,
    write_gsm_csv_report,
)
from speaker_recognition.exceptions import (
    DiarizationError,
    EmbeddingDimensionMismatchError,
    EmotionAnalysisError,
    EnrollmentValidationError,
    InvalidAudioError,
    ModelUnavailableError,
    NoSpeechDetectedError,
    SearchIndexMismatchError,
    SpeakerNotFoundError,
    SpeakerRecognitionError,
    TranscriptionError,
)
from speaker_recognition.pipeline import ApplicationServices, create_services
from speaker_recognition.utils.device import resolve_device
from speaker_recognition.utils.request_context import request_id_context
from speaker_recognition.utils.speaker_ids import generate_unique_speaker_id
from speaker_recognition.versions import ALGORITHM_VERSIONS

from .architecture_ui import ARCHITECTURE_UI_HTML
from .benchmark_details_ui import BENCHMARK_DETAILS_UI_HTML
from .config_ui import CONFIG_UI_HTML
from .dashboard_ui import DASHBOARD_UI_HTML
from .data_ui import DATA_UI_HTML
from .jobs import JobBusyError, JobManager
from .local_path_picker import select_local_path
from .speakers_ui import SPEAKERS_UI_HTML
from .theme import THEME_CSS, THEME_JS
from .user_ui import USER_UI_HTML

logger = logging.getLogger("speaker_recognition.api")
PROJECT_LOGO = Path(str(files("speaker_recognition").joinpath("_assets", "sesAtlas.jpeg")))


def _camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(item.capitalize() for item in rest)


def serialize(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        value = asdict(value)
    if isinstance(value, dict):
        return {_camel(str(key)): serialize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [serialize(item) for item in value]
    return value


def serialize_reference(reference: Any) -> dict[str, Any]:
    return {
        "id": reference.internal_id,
        "speakerId": reference.speaker_id,
        "displayName": reference.display_name,
        "modelKey": reference.model_key,
        "sourceName": reference.source_name,
        "recordingId": reference.recording_id,
        "channelIndex": reference.channel_index,
        "speechDurationSeconds": reference.speech_duration_seconds,
        "qualityScore": reference.quality_score,
        "vadActivityRatio": reference.vad_activity_ratio,
        "clippingRatio": reference.clipping_ratio,
        "active": reference.active,
    }


def processing_payload(result, emotion=None) -> dict[str, Any]:
    payload = {
        "file": result.file,
        "processing": {
            "sampleRate": result.sample_rate,
            "channelMode": result.channel_mode,
            "vadEnabled": result.vad_enabled,
            "diarizationEnabled": result.diarization_enabled,
            "embeddingModel": result.embedding_model,
            "searchBackend": result.search_backend,
        },
        "speakers": serialize(result.speakers),
        "timing": serialize(result.timing),
    }
    if emotion is not None:
        payload["emotion"] = serialize(emotion)
    return payload


def transcription_payload(result, artifacts: dict[str, str]) -> dict[str, Any]:
    return {"transcript": serialize(result), "artifacts": artifacts}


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
        """Build first and swap only after the new configuration is ready."""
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
    job_manager = JobManager()
    request_lease: ContextVar[dict[str, Any] | None] = ContextVar(
        "request_lease", default=None
    )

    def ensure_allowed_data_path(path: str | Path) -> Path:
        resolved = Path(path).expanduser().resolve()
        roots = [item.expanduser().resolve() for item in state.config.api.allowed_data_roots]
        if not any(resolved == root or resolved.is_relative_to(root) for root in roots):
            raise ValueError(
                f"Data source path '{resolved}' is outside api.allowed_data_roots "
                f"({[str(root) for root in roots]}). Add the folder to "
                "'İzinli veri kökleri' in the Ayarlar screen and apply."
            )
        return resolved

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        state.close()

    application = FastAPI(title="SesAtlas", version=__version__, lifespan=lifespan)
    application.state.service_state = state

    @application.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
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

    async def save_upload(upload: UploadFile) -> Path:
        max_upload_bytes = state.config.api.max_upload_bytes
        payload = await upload.read(max_upload_bytes + 1)
        if len(payload) > max_upload_bytes:
            raise HTTPException(status_code=413, detail="Uploaded audio exceeds max_upload_bytes")
        suffix = Path(upload.filename or "audio.wav").suffix or ".wav"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
            handle.write(payload)
        return Path(handle.name)

    def batch_upload_destination(root: Path, relative_path: str) -> Path:
        normalized = relative_path.strip().replace("\\", "/")
        relative = PurePosixPath(normalized)
        parts = relative.parts
        if (
            not normalized
            or relative.is_absolute()
            or any(part in {"", ".", ".."} for part in parts)
            or (parts and ":" in parts[0])
        ):
            raise EnrollmentValidationError(f"Invalid batch upload relative path: {relative_path}")
        destination = root.joinpath(*parts).resolve()
        resolved_root = root.resolve()
        if resolved_root not in destination.parents:
            raise EnrollmentValidationError(f"Batch upload path escapes its root: {relative_path}")
        return destination

    async def save_batch_upload(
        upload: UploadFile,
        root: Path,
        relative_path: str,
    ) -> Path:
        destination = batch_upload_destination(root, relative_path)
        payload = await upload.read()
        if len(payload) > state.config.api.max_upload_bytes:
            raise HTTPException(status_code=413, detail="Uploaded audio exceeds max_upload_bytes")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
        return destination

    @application.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/ui")

    @application.get("/ui", response_class=HTMLResponse, include_in_schema=False)
    def user_ui():
        return USER_UI_HTML

    @application.get("/ui/theme.css", include_in_schema=False)
    def theme_css():
        return Response(THEME_CSS, media_type="text/css")

    @application.get("/ui/theme.js", include_in_schema=False)
    def theme_js():
        return Response(THEME_JS, media_type="application/javascript")

    @application.get("/ui/logo", include_in_schema=False)
    def project_logo():
        return FileResponse(PROJECT_LOGO, media_type="image/jpeg")

    @application.get("/ui/settings", response_class=HTMLResponse, include_in_schema=False)
    def configuration_ui():
        return CONFIG_UI_HTML

    @application.get("/ui/architecture", response_class=HTMLResponse, include_in_schema=False)
    def architecture_ui():
        return ARCHITECTURE_UI_HTML

    @application.get("/ui/dashboard", response_class=HTMLResponse, include_in_schema=False)
    def dashboard_ui():
        return DASHBOARD_UI_HTML

    @application.get("/ui/data", response_class=HTMLResponse, include_in_schema=False)
    def data_ui():
        return DATA_UI_HTML

    @application.get(
        "/ui/benchmark-details", response_class=HTMLResponse, include_in_schema=False
    )
    def benchmark_details_ui():
        return BENCHMARK_DETAILS_UI_HTML

    @application.get("/ui/speakers", response_class=HTMLResponse, include_in_schema=False)
    def speakers_ui():
        return SPEAKERS_UI_HTML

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
            candidate.search.metric = cast(
                MatchingMetric, str(options.get("metric", "cosine"))
            )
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
                        candidate.identification.similarity_threshold = (
                            profile.similarity_threshold
                        )
                    else:
                        candidate.identification.metric_profiles[candidate.search.metric] = profile
                if "margin" in options:
                    profile = candidate.identification.profile_for(candidate.search.metric)
                    profile.min_top1_top2_margin = float(options["margin"])
                    if candidate.search.metric == "cosine":
                        candidate.identification.min_top1_top2_margin = (
                            profile.min_top1_top2_margin
                        )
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
        already_registered = any(
            Path(item["path"]) == database.resolve() for item in sources
        )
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
        selection = str(payload.get("selection", "all"))
        if selection == "all":
            return available
        if selection == "count":
            limit = int(payload.get("limit", 0))
            if limit < 1:
                raise ValueError("limit must be positive")
            return available[:limit]
        if selection == "selected":
            requested = [str(item) for item in payload.get("speakerIds", [])]
            selected = [item for item in available if item in requested]
            if not selected:
                raise ValueError("Select at least one available speaker")
            return selected
        raise ValueError("selection must be all, count, or selected")

    @application.post("/v1/data-sources/{source_id}/enroll")
    def enroll_from_data_source(source_id: str, payload: Annotated[dict[str, Any], Body()]):
        handle = job_manager.begin("enroll", 0, "Envanter taranıyor…")
        try:
            source = data_sources.get(source_id)
            ensure_allowed_data_path(source["path"])
            runtime = services()
            if source["sourceType"] == "folder" and source.get("folderLayout") == "gsm":
                enrollment_config = state.config.enrollment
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
                handle.update(total=len(entries), current="Kayıt başlatılıyor…")
                return serialize(
                    enroll_batch(
                        runtime.enrollment,
                        entries,
                        source["path"],
                        progress_cb=lambda done, total, current: handle.advance(current=current),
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
                handle.update(total=len(entries), current="Kayıt başlatılıyor…")
                return serialize(
                    enroll_batch(
                        services().enrollment,
                        entries,
                        source["path"],
                        progress_cb=lambda done, total, current: handle.advance(current=current),
                    )
                )

            runtime = services()
            connection = sqlite3.connect(
                f"file:{Path(source['path']).resolve()}?mode=ro", uri=True
            )
            connection.row_factory = sqlite3.Row
            imported: list[dict[str, Any]] = []
            try:
                for speaker_id in sorted(selected):
                    row = connection.execute(
                        """SELECT s.external_id, s.display_name, p.embedding, p.dimension,
                                  p.reference_count
                           FROM speakers s JOIN speaker_profiles p ON p.speaker_id=s.id
                           WHERE s.external_id=? AND s.active=1 AND p.model_key=?""",
                        (speaker_id, runtime.embedder.model_key),
                    ).fetchone()
                    if row is None:
                        imported.append({"speakerId": speaker_id, "status": "INCOMPATIBLE_MODEL"})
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
    def process_data_source_audio(
        source_id: str, payload: Annotated[dict[str, Any], Body()]
    ):
        try:
            source = data_sources.get(source_id)
            ensure_allowed_data_path(source["path"])
            path = data_sources.resolve_audio(source_id, str(payload.get("relativePath", "")))
            operation = str(payload.get("operation", "identify"))
            runtime = services()
            if operation == "identify":
                return {
                    "results": serialize(
                        runtime.pipeline.identify_metrics(
                            path, ["hybrid", "cosine", "l2", "hamming"]
                        )
                    )
                }
            if operation == "verify":
                speaker_id = str(payload.get("speakerId", "")).strip()
                if not speaker_id:
                    raise ValueError("speakerId is required for verification")
                return serialize(runtime.pipeline.verify(path, speaker_id, payload.get("metric")))
            if operation == "process":
                result = runtime.pipeline.process(path, payload.get("metric"))
                emotion = runtime.emotion.analyze_audio(path) if runtime.emotion else None
                return processing_payload(result, emotion)
            if operation == "emotion":
                if runtime.emotion is None:
                    raise ModelUnavailableError("Emotion analysis is disabled")
                return serialize(runtime.emotion.analyze_audio(path))
            if operation == "transcribe":
                if runtime.transcription is None:
                    raise ModelUnavailableError("Speech-to-text is disabled")
                stt_result, artifacts = runtime.transcription.transcribe(path, path.name)
                return transcription_payload(stt_result, artifacts)
            raise ValueError("Unsupported operation")
        except (KeyError, OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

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
                ensure_allowed_data_path(str(raw_path).strip())
                if raw_path is not None
                else None
            )
            raw_pattern = payload.get("speakerIdPattern")
            pattern_changed = "speakerIdPattern" in payload
            source = data_sources.update(
                source_id,
                name=payload.get("name"),
                path=(
                    allowed_path
                ),
                source_type=payload.get("sourceType"),
                enabled=payload.get("enabled"),
                refresh=bool(payload.get("refresh", False)),
                speaker_id_pattern=(
                    str(raw_pattern).strip() or None
                    if raw_pattern is not None
                    else None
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
        destination = Path("config/application-gui.yaml")
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(".yaml.tmp")
        try:
            with temporary.open("w", encoding="utf-8", newline="\n") as handle:
                yaml.safe_dump(
                    config_value.model_dump(mode="json"),
                    handle,
                    allow_unicode=True,
                    sort_keys=False,
                )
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

    @application.exception_handler(JobBusyError)
    async def job_busy_handler(_: Request, exc: JobBusyError):
        return JSONResponse(
            status_code=409,
            content={"error": "JOB_BUSY", "detail": str(exc)},
        )

    @application.exception_handler(SpeakerRecognitionError)
    async def domain_error_handler(_: Request, exc: SpeakerRecognitionError):
        if isinstance(exc, SpeakerNotFoundError):
            status = 404
        elif isinstance(exc, ModelUnavailableError | DiarizationError):
            status = 503
        elif isinstance(exc, SearchIndexMismatchError | EmbeddingDimensionMismatchError):
            status = 409
        elif isinstance(
            exc,
            InvalidAudioError
            | NoSpeechDetectedError
            | EnrollmentValidationError
            | EmotionAnalysisError
            | TranscriptionError,
        ):
            status = 422
        else:
            status = 400
        return JSONResponse(
            status_code=status, content={"error": type(exc).__name__, "detail": str(exc)}
        )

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
            "devices": {
                "app": resolved(current.app.device),
                "embedding": component_device(
                    runtime.embedder, current.embedding.device
                ),
                "vad": (
                    f"{current.vad.provider} (cpu)"
                    if current.vad.enabled
                    else "disabled"
                ),
                "diarization": (
                    current.diarization.provider
                    if current.diarization.enabled
                    else "disabled"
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
        current_config = extract_extraction_config(runtime.config)
        current_fingerprint = compute_fingerprint(current_config)
        all_refs = runtime.repository.list_references(
            runtime.embedder.model_key, active_only=True
        )
        mismatched_speakers = set()
        for ref in all_refs:
            if ref.config_fingerprint and ref.config_fingerprint != current_fingerprint:
                mismatched_speakers.add(ref.speaker_id)
        return {
            "currentConfig": current_config,
            "currentFingerprint": current_fingerprint,
            "mismatchedSpeakerCount": len(mismatched_speakers),
            "mismatchedSpeakerIds": list(mismatched_speakers),
        }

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
        runtime.search.rebuild(
            repository.list_profiles(runtime.embedder.model_key),
            repository.catalog_revision,
            repository.list_references(runtime.embedder.model_key) or None,
        )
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
                    quality_weight=(
                        runtime.enrollment.config.quality_selection_weight
                    ),
                    diversity_weight=(
                        runtime.enrollment.config.diversity_selection_weight
                    ),
                )
        except SpeakerNotFoundError:
            pass
        runtime.search.rebuild(
            repository.list_profiles(runtime.embedder.model_key),
            repository.catalog_revision,
            repository.list_references(runtime.embedder.model_key) or None,
        )
        profile = None
        with suppress(SpeakerNotFoundError):
            profile = repository.get_profile(target_id, runtime.embedder.model_key)
        return {
            "status": "MERGED",
            "targetId": target_id,
            "summary": serialize(summary),
            "activeReferenceCount": profile.reference_count if profile else 0,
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
        runtime.search.rebuild(
            runtime.repository.list_profiles(runtime.embedder.model_key),
            runtime.repository.catalog_revision,
            runtime.repository.list_references(runtime.embedder.model_key) or None,
        )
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
        source_type: Annotated[
            Literal["directory", "manifest", "external_mapping"], Form()
        ],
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
        handle = job_manager.begin("enroll", len(audio_files), "Yüklemeler hazırlanıyor…")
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
            for upload, relative_path in zip(audio_files, relative_paths, strict=True):
                destination = batch_upload_destination(root, relative_path)
                if destination in seen_paths:
                    raise EnrollmentValidationError(
                        f"Duplicate batch upload relative path: {relative_path}"
                    )
                seen_paths.add(destination)
                await save_batch_upload(upload, root, relative_path)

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

            handle.update(total=len(entries), current="Kayıt başlatılıyor…")
            return serialize(
                enroll_batch(
                    services().enrollment,
                    entries,
                    source,
                    progress_cb=lambda done, total, current: handle.advance(current=current),
                )
            )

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
        """Enroll customer and call-center speakers from a GSM phone-number folder."""
        handle = job_manager.begin("enroll", 0, "GSM klasörü taranıyor…")
        try:
            directory = ensure_allowed_data_path(str(payload.get("directory", "")))
            enrollment_config = state.config.enrollment
            runtime = services()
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
            selected_phones = {
                str(item) for item in payload.get("phoneNumbers", []) if str(item)
            }
            entries = filter_entries_by_phones(entries, selected_phones)
            if not entries:
                raise ValueError("No phone number selection matches enrollable speakers")
            handle.update(total=len(entries), current="Kayıt başlatılıyor…")
            return serialize(
                enroll_batch(
                    runtime.enrollment,
                    entries,
                    directory,
                    progress_cb=lambda done, total, current: handle.advance(current=current),
                )
            )
        except (EnrollmentValidationError, OSError, ValueError) as exc:
            handle.fail(str(exc))
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        finally:
            job_manager.finish()

    @application.get("/v1/jobs/active")
    def active_job():
        snapshot = job_manager.snapshot()
        return snapshot if snapshot is not None else {"active": False}

    @application.delete("/v1/speakers/{speaker_id}", status_code=204)
    def delete_speaker(speaker_id: str):
        runtime = services()
        runtime.repository.delete_speaker(speaker_id)
        runtime.search.rebuild(
            runtime.repository.list_profiles(runtime.embedder.model_key),
            runtime.repository.catalog_revision,
            runtime.repository.list_references(runtime.embedder.model_key) or None,
        )
        return None

    @application.post("/v1/embed")
    async def embed(
        audio_file: Annotated[UploadFile, File()],
        include_embedding: Annotated[bool, Query()] = False,
    ):
        path = await save_upload(audio_file)
        try:
            vector = services().pipeline.embed_file(path)
            result: dict[str, Any] = {
                "embeddingModel": services().embedder.model_key,
                "dimension": int(vector.size),
                "normalized": True,
            }
            if include_embedding:
                if not state.config.api.expose_embeddings:
                    raise HTTPException(
                        status_code=403, detail="Embedding responses are disabled by configuration"
                    )
                result["embedding"] = vector.tolist()
            return result
        finally:
            path.unlink(missing_ok=True)

    @application.post("/v1/verify")
    async def verify(
        speaker_id: Annotated[str, Form()],
        audio_file: Annotated[UploadFile, File()],
        metric: Annotated[
            Literal["cosine", "l2", "hamming", "hybrid"] | None, Form()
        ] = None,
    ):
        path = await save_upload(audio_file)
        try:
            return serialize(services().pipeline.verify(path, speaker_id, metric))
        finally:
            path.unlink(missing_ok=True)

    @application.post("/v1/identify")
    async def identify(
        audio_file: Annotated[UploadFile, File()],
        metric: Annotated[
            Literal["cosine", "l2", "hamming", "hybrid"] | None, Form()
        ] = None,
        all_metrics: Annotated[bool, Form()] = False,
    ):
        path = await save_upload(audio_file)
        try:
            pipeline = services().pipeline
            if all_metrics:
                results = pipeline.identify_metrics(
                    path, ["hybrid", "cosine", "l2", "hamming"]
                )
                return {"results": serialize(results)}
            result = pipeline.process(path, metric)
            if len(result.speakers) != 1:
                raise InvalidAudioError(
                    "Identify expects one speaker stream; use /v1/process for multi-speaker audio"
                )
            return serialize(result.speakers[0])
        finally:
            path.unlink(missing_ok=True)

    @application.post("/v1/diarize")
    async def diarize(audio_file: Annotated[UploadFile, File()]):
        path = await save_upload(audio_file)
        try:
            return {"segments": serialize(services().pipeline.diarize(path))}
        finally:
            path.unlink(missing_ok=True)

    @application.post("/v1/process")
    async def process(
        audio_file: Annotated[UploadFile, File()],
        metric: Annotated[
            Literal["cosine", "l2", "hamming", "hybrid"] | None, Form()
        ] = None,
    ):
        path = await save_upload(audio_file)
        try:
            runtime = services()
            result = runtime.pipeline.process(path, metric)
            emotion_result = runtime.emotion.analyze_audio(path) if runtime.emotion else None
            return processing_payload(result, emotion_result)
        finally:
            path.unlink(missing_ok=True)

    @application.post("/v1/emotion")
    async def analyze_emotion(audio_file: Annotated[UploadFile, File()]):
        path = await save_upload(audio_file)
        try:
            runtime = services()
            if runtime.emotion is None:
                raise ModelUnavailableError("Emotion analysis is disabled by configuration")
            return serialize(runtime.emotion.analyze_audio(path))
        finally:
            path.unlink(missing_ok=True)

    @application.post("/v1/transcribe")
    async def transcribe(audio_file: Annotated[UploadFile, File()]):
        path = await save_upload(audio_file)
        try:
            runtime = services()
            if runtime.transcription is None:
                raise ModelUnavailableError("Speech-to-text is disabled by configuration")
            result, artifacts = runtime.transcription.transcribe(
                path, audio_file.filename or "audio"
            )
            return transcription_payload(result, artifacts)
        finally:
            path.unlink(missing_ok=True)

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
        profiles = runtime.repository.list_profiles(runtime.embedder.model_key)
        references = runtime.repository.list_references(runtime.embedder.model_key)
        runtime.search.rebuild(profiles, runtime.repository.catalog_revision, references or None)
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
