"""Shared API helpers: uploads, data-source guards, speaker selection."""

import tempfile
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import HTTPException, UploadFile

from speaker_recognition.exceptions import EnrollmentValidationError


def ensure_allowed_data_path(path: str | Path, allowed_roots: list[Path]) -> Path:
    resolved = Path(path).expanduser().resolve()
    roots = [item.expanduser().resolve() for item in allowed_roots]
    if not any(resolved == root or resolved.is_relative_to(root) for root in roots):
        raise ValueError(
            f"Data source path '{resolved}' is outside api.allowed_data_roots "
            f"({[str(root) for root in roots]}). Add the folder to "
            "'İzinli veri kökleri' in the Ayarlar screen and apply."
        )
    return resolved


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


@asynccontextmanager
async def temp_upload_file(upload: UploadFile, max_upload_bytes: int) -> AsyncGenerator[Path, None]:
    payload = await upload.read(max_upload_bytes + 1)
    if len(payload) > max_upload_bytes:
        raise HTTPException(status_code=413, detail="Uploaded audio exceeds max_upload_bytes")
    suffix = Path(upload.filename or "audio.wav").suffix or ".wav"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
        handle.write(payload)
    path = Path(handle.name)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)
