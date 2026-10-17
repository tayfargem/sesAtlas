"""Routes that bring audio in from outside the registered data sources.

An import is *staged*, not analysed: it lands as a real file in the ``imports`` folder
data source and the response names the ``sourceId``/``relativePath`` pair the ordinary
analyse/enrol screens already accept. That indirection is deliberate — it means an
imported file needs no new job type, no retention token and no special case in the
inference executor, which only ever receives a filesystem path.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from sa_app.api.helpers import ensure_allowed_data_path
from sa_app.audio_import import (
    ImportRejectedError,
    fetch_url,
    stage_upload,
)
from sa_core.audio import create_transcoder
from sa_core.exceptions import InvalidAudioError, ModelUnavailableError
from sa_core.media.download import DownloadRejectedError

logger = logging.getLogger("sa_app.api.routers.imports")

router = APIRouter()


class UrlImportRequest(BaseModel):
    """Boundary schema for a URL import; the URL itself is validated in the service."""

    model_config = {"extra": "forbid"}

    url: str = Field(min_length=1, max_length=2048)


def _runtime(request: Request):
    return request.app.state.service_state


def _registry(request: Request):
    return request.app.state.data_sources


def _import_root(request: Request) -> Path:
    """The staging directory, confirmed to be analysable before anything is written.

    ``/ui/analyze`` gates every run on ``ensure_allowed_data_path``, so an import staged
    outside ``api.allowed_data_roots`` would be created and then be invisible to the very
    pipeline it exists to feed. Refusing up front keeps the two in agreement.
    """
    config = _runtime(request).config
    root = Path(config.paths.imports)
    if config.api.import_requires_allowed_root:
        ensure_allowed_data_path(root, config.api.allowed_data_roots)
    return root


def _serialize(imported: Any) -> dict[str, Any]:
    return {
        "sourceId": imported.source_id,
        "relativePath": imported.relative_path,
        "originalName": imported.original_name,
        "transcoded": imported.transcoded,
        "byteSize": imported.byte_size,
    }


def _translate(exc: Exception) -> HTTPException:
    """Map an import failure onto its HTTP status, never a raw traceback."""
    if isinstance(exc, ImportRejectedError | DownloadRejectedError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, ModelUnavailableError):
        # A named optional dependency or binary is missing: actionable, and a client
        # error rather than a server fault.
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, InvalidAudioError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, ValueError):
        # ensure_allowed_data_path's allowlist refusal, and the registry's
        # duplicate-path/validation errors: the operator can act on both.
        return HTTPException(status_code=422, detail=str(exc))
    logger.exception("import_failed")
    return HTTPException(status_code=500, detail="The import could not be completed.")


@router.post("/v1/imports/upload", status_code=201)
async def import_upload(request: Request, audio: Annotated[UploadFile, File()]) -> dict[str, Any]:
    """Stage one uploaded audio file into the imports source."""
    config = _runtime(request).config
    if not config.api.import_enabled:
        raise HTTPException(status_code=503, detail="Import is disabled by configuration")
    # Read one byte past the limit so an over-sized upload is refused without buffering
    # the whole thing, exactly as temp_upload_file does.
    payload = await audio.read(config.api.max_upload_bytes + 1)
    if len(payload) > config.api.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Uploaded audio exceeds api.max_upload_bytes")
    try:
        imported = await run_in_threadpool(
            stage_upload,
            _registry(request),
            _import_root(request),
            payload,
            filename=audio.filename,
            transcoder=create_transcoder(config.audio.transcoder),
        )
    except Exception as exc:
        raise _translate(exc) from exc
    return _serialize(imported)


@router.post("/v1/imports/url", status_code=201)
def import_url(request: Request, payload: Annotated[UrlImportRequest, Body()]) -> dict[str, Any]:
    """Fetch one audio stream from a URL into the imports source."""
    config = _runtime(request).config
    if not config.api.import_enabled:
        raise HTTPException(status_code=503, detail="Import is disabled by configuration")
    if not config.api.import_url_enabled:
        raise HTTPException(
            status_code=403,
            detail="URL import is disabled. Enable api.import_url_enabled to allow it.",
        )
    try:
        imported = fetch_url(
            _registry(request),
            _import_root(request),
            payload.url,
            transcoder=create_transcoder(config.audio.transcoder),
            audio=config.audio,
            max_bytes=config.api.max_upload_bytes,
            timeout_seconds=config.api.import_url_timeout_seconds,
            max_duration_seconds=config.api.import_url_max_duration_seconds,
        )
    except Exception as exc:
        raise _translate(exc) from exc
    return _serialize(imported)
