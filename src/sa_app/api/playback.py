# ruff: noqa: E501
"""Short-lived audio playback store for uploaded files.

Uploaded files are deleted right after their processing request finishes,
so results screens cannot replay them. This module retains a copy of a
single-file upload for a bounded lifetime under an unguessable token and
serves it back through ``/v1/playback/{token}``.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import threading
import time
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

logger = logging.getLogger("sa_app.api.playback")

DEFAULT_TTL_SECONDS = 30 * 60

AUDIO_MIME_TYPES = {
    ".wav": "audio/wav",
    ".flac": "audio/flac",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".m4a": "audio/mp4",
    ".aif": "audio/aiff",
    ".aiff": "audio/aiff",
}


def audio_media_type(suffix: str) -> str:
    """Map a lowercase file suffix to an audio media type."""
    return AUDIO_MIME_TYPES.get(suffix.lower(), "application/octet-stream")


class PlaybackStore:
    """Retain uploaded audio files under unguessable tokens with a TTL.

    The store is bounded in two dimensions so an unauthenticated client cannot
    fill the temp filesystem: entries expire after ``ttl_seconds`` and at most
    ``max_entries`` are retained (the least recently inserted is evicted to
    make room). Expired entries are also swept lazily on every retain, not
    only at shutdown.
    """

    def __init__(self, ttl_seconds: int = DEFAULT_TTL_SECONDS, *, max_entries: int = 64):
        self.ttl_seconds = int(ttl_seconds)
        self.max_entries = max(int(max_entries), 1)
        self._root = Path(tempfile.mkdtemp(prefix="sesatlas-playback-"))
        self._lock = threading.RLock()
        self._entries: dict[str, tuple[Path, float]] = {}

    def _evict_locked(self) -> None:
        """Drop expired and overflow entries; the caller holds the lock."""
        now = time.monotonic()
        expired = [
            token
            for token, (_path, created) in self._entries.items()
            if now - created > self.ttl_seconds
        ]
        for token in expired:
            self._remove(self._entries.pop(token)[0])
        while len(self._entries) >= self.max_entries:
            # dicts preserve insertion order; the first key is the oldest entry.
            token = next(iter(self._entries))
            self._remove(self._entries.pop(token)[0])

    def retain(self, source: Path) -> str:
        """Copy ``source`` into the store and return its playback token."""
        token = uuid4().hex
        destination = self._root / f"{token}{source.suffix or ''}"
        shutil.copy2(source, destination)
        with self._lock:
            self._evict_locked()
            self._entries[token] = (destination, time.monotonic())
        return token

    def retain_tree(self, root: Path) -> str:
        """Copy a whole directory tree into the store and return its token.

        Used to keep an uploaded batch (folder) analysis sliceable for the
        detected-speaker save actions after the request finishes.
        """
        token = uuid4().hex
        destination = self._root / token
        shutil.copytree(root, destination)
        with self._lock:
            self._evict_locked()
            self._entries[token] = (destination, time.monotonic())
        return token

    def _remove(self, path: Path) -> None:
        """Delete a retained entry, whether it is a file or a directory tree."""
        with suppress(OSError):
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)

    def resolve(self, token: str) -> Path:
        """Return the stored path for ``token`` or raise KeyError when expired/missing."""
        with self._lock:
            entry = self._entries.get(token)
            if entry is None:
                raise KeyError(token)
            path, created = entry
            if time.monotonic() - created > self.ttl_seconds:
                self._entries.pop(token, None)
                self._remove(path)
                raise KeyError(token)
            return path

    def sweep(self) -> None:
        """Drop expired entries and delete their files."""
        with self._lock:
            expired = [
                token
                for token, (path, created) in self._entries.items()
                if time.monotonic() - created > self.ttl_seconds
            ]
            for token in expired:
                path = self._entries.pop(token)[0]
                self._remove(path)
            logger.info("playback sweep removed %s expired entries", len(expired))

    def close(self) -> None:
        with self._lock:
            for _token, (path, _created) in self._entries.items():
                self._remove(path)
            self._entries.clear()
        with suppress(OSError):
            shutil.rmtree(self._root, ignore_errors=True)
