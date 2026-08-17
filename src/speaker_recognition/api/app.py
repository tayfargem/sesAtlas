import logging
import os
import tempfile
import uuid
from contextlib import asynccontextmanager
from dataclasses import asdict, is_dataclass
from pathlib import Path, PurePosixPath
from threading import RLock
from typing import Annotated, Any, Literal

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
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import ValidationError

from speaker_recognition.audio import TelephonyLiveStreamHandler, parse_stream_command
from speaker_recognition.benchmark import list_benchmark_runs
from speaker_recognition.config import ApplicationConfig, load_config
from speaker_recognition.enrollment import (
    enroll_batch,
    entries_from_directory,
    entries_from_manifest,
)
from speaker_recognition.exceptions import (
    DiarizationError,
    EmbeddingDimensionMismatchError,
    EnrollmentValidationError,
    InvalidAudioError,
    ModelUnavailableError,
    NoSpeechDetectedError,
    SearchIndexMismatchError,
    SpeakerNotFoundError,
    SpeakerRecognitionError,
)
from speaker_recognition.pipeline import ApplicationServices, create_services
from speaker_recognition.utils.request_context import request_id_context

from .architecture_ui import ARCHITECTURE_UI_HTML
from .config_ui import CONFIG_UI_HTML
from .dashboard_ui import DASHBOARD_UI_HTML
from .user_ui import USER_UI_HTML

logger = logging.getLogger("speaker_recognition.api")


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


def processing_payload(result) -> dict[str, Any]:
    return {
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


class ServiceState:
    def __init__(self, config: ApplicationConfig):
        self.config = config
        self.services: ApplicationServices | None = None
        self.error: str | None = None
        self._lock = RLock()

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
            previous.close()
        return replacement

    def close(self) -> None:
        with self._lock:
            if self.services:
                self.services.close()
                self.services = None


def create_app(config: ApplicationConfig | None = None) -> FastAPI:
    selected = config or load_config()
    state = ServiceState(selected)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        state.close()

    application = FastAPI(title="Speaker Recognition PoC", version="0.1.0", lifespan=lifespan)
    application.state.service_state = state

    @application.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        token = request_id_context.set(request_id)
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
            request_id_context.reset(token)

    def services() -> ApplicationServices:
        return state.get()

    def validated_config(payload: dict[str, Any]) -> ApplicationConfig:
        try:
            return ApplicationConfig.model_validate(payload)
        except ValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail=exc.errors(include_url=False, include_context=False),
            ) from exc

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

    @application.get("/ui/settings", response_class=HTMLResponse, include_in_schema=False)
    def configuration_ui():
        return CONFIG_UI_HTML

    @application.get("/ui/architecture", response_class=HTMLResponse, include_in_schema=False)
    def architecture_ui():
        return ARCHITECTURE_UI_HTML

    @application.get("/ui/dashboard", response_class=HTMLResponse, include_in_schema=False)
    def dashboard_ui():
        return DASHBOARD_UI_HTML

    @application.get("/v1/benchmarks")
    def benchmark_history(limit: Annotated[int, Query(ge=1, le=500)] = 100):
        return {
            "runs": list_benchmark_runs(state.config.benchmark.history_directory, limit),
            "historyDirectory": str(state.config.benchmark.history_directory),
        }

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
        config_value = validated_config(payload)
        previous_model = state.services.embedder.model_key if state.services is not None else None
        runtime = state.apply(config_value)
        profile_count = len(runtime.repository.list_profiles(runtime.embedder.model_key))
        return {
            "status": "APPLIED",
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
        config_value = validated_config(payload)
        destination = Path("config/application-gui.yaml")
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(".yaml.tmp")
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            yaml.safe_dump(
                config_value.model_dump(mode="json"),
                handle,
                allow_unicode=True,
                sort_keys=False,
            )
        temporary.replace(destination)
        return {
            "status": "SAVED",
            "path": str(destination),
            "config": config_value.model_dump(mode="json"),
        }

    @application.exception_handler(SpeakerRecognitionError)
    async def domain_error_handler(_: Request, exc: SpeakerRecognitionError):
        if isinstance(exc, SpeakerNotFoundError):
            status = 404
        elif isinstance(exc, ModelUnavailableError | DiarizationError):
            status = 503
        elif isinstance(exc, SearchIndexMismatchError | EmbeddingDimensionMismatchError):
            status = 409
        elif isinstance(exc, InvalidAudioError | NoSpeechDetectedError | EnrollmentValidationError):
            status = 422
        else:
            status = 400
        return JSONResponse(
            status_code=status, content={"error": type(exc).__name__, "detail": str(exc)}
        )

    @application.get("/health")
    def health():
        return {"status": "alive"}

    @application.get("/ready")
    def ready():
        try:
            runtime = services()
            runtime.repository.db.connection.execute("SELECT 1").fetchone()
            current = state.config
            if current.vad.enabled and hasattr(runtime.pipeline.vad, "_load"):
                runtime.pipeline.vad._load()
            if current.diarization.enabled:
                diarizer = runtime.pipeline.diarizer
                missing = [
                    str(path)
                    for path in (
                        getattr(diarizer, "segmentation_model", None),
                        getattr(diarizer, "embedding_model", None),
                    )
                    if path is not None and not path.is_file()
                ]
                if missing:
                    raise ModelUnavailableError(
                        "Diarization model files are missing: " + ", ".join(missing)
                    )
            return {
                "status": "ready",
                "components": {
                    "database": "ready",
                    "embedding": runtime.embedder.model_key,
                    "device": getattr(runtime.embedder, "device", "cpu"),
                    "search": current.search.backend,
                },
            }
        except Exception as exc:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "detail": str(exc)},
            )

    @application.get("/v1/speakers")
    def list_speakers():
        return {"speakers": serialize(services().repository.list_speakers())}

    @application.post("/v1/enrollment")
    async def enroll(
        speaker_id: Annotated[str, Form()],
        audio_files: Annotated[list[UploadFile], File()],
        display_name: Annotated[str | None, Form()] = None,
    ):
        paths = [await save_upload(upload) for upload in audio_files]
        try:
            result = services().enrollment.enroll(speaker_id, paths, display_name)
            return serialize(result)
        finally:
            for path in paths:
                path.unlink(missing_ok=True)

    @application.post("/v1/enrollment/batch")
    async def enroll_batch_endpoint(
        source_type: Annotated[Literal["directory", "manifest"], Form()],
        audio_files: Annotated[list[UploadFile], File()],
        relative_paths: Annotated[list[str], Form()],
        manifest_file: Annotated[UploadFile | None, File()] = None,
    ):
        if len(audio_files) != len(relative_paths):
            raise EnrollmentValidationError(
                "audio_files and relative_paths must contain the same number of items"
            )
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
                entries = entries_from_directory(root)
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
                entries = entries_from_manifest(manifest_path)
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

            return serialize(enroll_batch(services().enrollment, entries, source))

    @application.delete("/v1/speakers/{speaker_id}", status_code=204)
    def delete_speaker(speaker_id: str):
        runtime = services()
        runtime.repository.delete_speaker(speaker_id)
        runtime.search.rebuild(
            runtime.repository.list_profiles(runtime.embedder.model_key),
            runtime.repository.catalog_revision,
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
    async def verify(speaker_id: Annotated[str, Form()], audio_file: Annotated[UploadFile, File()]):
        path = await save_upload(audio_file)
        try:
            return serialize(services().pipeline.verify(path, speaker_id))
        finally:
            path.unlink(missing_ok=True)

    @application.post("/v1/identify")
    async def identify(audio_file: Annotated[UploadFile, File()]):
        path = await save_upload(audio_file)
        try:
            result = services().pipeline.process(path)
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
    async def process(audio_file: Annotated[UploadFile, File()]):
        path = await save_upload(audio_file)
        try:
            return processing_payload(services().pipeline.process(path))
        finally:
            path.unlink(missing_ok=True)

    @application.websocket("/v1/stream")
    async def live_stream(websocket: WebSocket):
        await websocket.accept()
        handler = TelephonyLiveStreamHandler(state.config.audio.max_duration_seconds)
        await websocket.send_json(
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
            }
        )
        try:
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                try:
                    if message.get("bytes") is not None:
                        await websocket.send_json(handler.append(message["bytes"]))
                        continue
                    if message.get("text") is None:
                        continue
                    command = parse_stream_command(message["text"])
                    if command == "process":
                        result = handler.process(services().pipeline)
                        await websocket.send_json(
                            {"type": "result", **processing_payload(result)}
                        )
                    elif command == "reset":
                        handler.reset()
                        await websocket.send_json({"type": "reset", "status": "ok"})
                    else:
                        await websocket.send_json({"type": "closing"})
                        await websocket.close()
                        break
                except (SpeakerRecognitionError, ValueError) as exc:
                    await websocket.send_json(
                        {"type": "error", "error": type(exc).__name__, "detail": str(exc)}
                    )
        except WebSocketDisconnect:
            pass

    @application.post("/v1/index/rebuild")
    def rebuild_index():
        runtime = services()
        profiles = runtime.repository.list_profiles(runtime.embedder.model_key)
        runtime.search.rebuild(profiles, runtime.repository.catalog_revision)
        return {
            "status": "REBUILT",
            "modelKey": runtime.embedder.model_key,
            "vectorCount": len(profiles),
            "catalogRevision": runtime.repository.catalog_revision,
        }

    return application


logging.basicConfig(level=os.getenv("SPEAKER_LOG_LEVEL", "INFO"))
app = create_app()
