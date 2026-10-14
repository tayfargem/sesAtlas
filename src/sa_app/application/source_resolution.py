"""Application-layer resolution of retained and registered audio sources."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol


class SourceResolutionError(ValueError):
    """Base error for an invalid or inaccessible audio source."""


class SourceExpiredError(SourceResolutionError):
    """Raised when a retained upload token is no longer available."""


class SourcePathError(SourceResolutionError):
    """Raised when a source path escapes its approved root or is not usable."""


class SourceNotFoundError(SourcePathError):
    """Raised when a source path resolves correctly but the file is gone.

    Callers map this to 404 while every other :class:`SourcePathError` is a
    client error (422); the distinction is typed rather than read back out of
    the message text.
    """


class PlaybackSource(Protocol):
    def resolve(self, token: str) -> Path: ...


class FolderSourceRegistry(Protocol):
    def list(self) -> list[dict[str, Any]]: ...


def resolve_process_source(
    source: dict[str, Any],
    *,
    playback: PlaybackSource,
    data_sources: FolderSourceRegistry,
    enrollment_root: Path,
    allowed_data_roots: list[Path],
) -> Path:
    """Resolve a process-save source without depending on FastAPI."""
    token = str(source.get("token") or "").strip()
    raw_path = str(source.get("path") or "").strip()
    if token:
        try:
            root = playback.resolve(token)
        except KeyError as exc:
            raise SourceExpiredError(
                "Bu analizin sesi sunucuda artık saklanmıyor (saklama süresi doldu)."
            ) from exc
        if not raw_path:
            return root
        resolved_root = root.resolve()
        candidate = (root / raw_path).resolve()
        if candidate != resolved_root and not candidate.is_relative_to(resolved_root):
            raise SourcePathError("Ses yolu saklama alanının dışında")
        if not candidate.is_file():
            raise SourceNotFoundError("Saklanan ses dosyası bulunamadı")
        return candidate

    if not raw_path:
        raise SourcePathError("source.token veya source.path gerekli")
    candidate = Path(raw_path).expanduser().resolve()
    store_root = enrollment_root.resolve()
    if candidate.is_file() and store_root in candidate.parents:
        return candidate

    roots = [item.expanduser().resolve() for item in allowed_data_roots]
    for item in data_sources.list():
        if item.get("sourceType") != "folder":
            continue
        if not item.get("enabled", True):
            # A disabled source is operator-removed from the workflow; its
            # files must not stay reachable through process-save either.
            continue
        try:
            root = Path(item["path"]).expanduser().resolve()
        except (OSError, TypeError, ValueError):
            continue
        if not any(root == approved or root.is_relative_to(approved) for approved in roots):
            continue
        if candidate.is_file() and candidate.is_relative_to(root):
            return candidate
    raise SourcePathError("Ses yolu tanınan bir veri kaynağı veya kütüphane deposu içinde değil")
