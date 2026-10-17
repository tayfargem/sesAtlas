"""Small shared helpers that were duplicated verbatim across engine packages.

Each of these existed as two or more identical private copies. Consolidating them
keeps one definition of "now" and one retention sweep, so a fix to one reaches
every caller instead of the copies drifting apart.
"""

from __future__ import annotations

import shutil
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

#: Read size for a file digest. Model archives are large, so a megabyte at a time
#: keeps the memory ceiling flat regardless of file size; the value does not change
#: the digest, only how much is buffered to produce it.
HASH_CHUNK_BYTES = 1024 * 1024


def utc_now_iso() -> str:
    """The current UTC time as an ISO-8601 string.

    Every persisted timestamp in the project is an ISO string in UTC, so a row
    written through the repository and one written through the data-source registry
    sort and compare the same way.
    """
    return datetime.now(UTC).isoformat()


def new_run_directory(root: str | Path) -> tuple[datetime, Path]:
    """Create and return a fresh ``date/run-id`` directory under ``root``.

    The transcript and synthesis stores share this layout: runs are grouped by
    UTC date so the retention sweep can delete whole days, and the run id is
    time-of-day plus a short uuid so two runs in the same second never collide.
    Returns the creation timestamp too, because both stores stamp it into their
    result metadata; the caller must use the same instant, not a second ``now()``.
    """
    now = datetime.now(UTC)
    run_id = f"{now.strftime('%H%M%S')}-{uuid4().hex[:8]}"
    directory = Path(root) / now.date().isoformat() / run_id
    directory.mkdir(parents=True, exist_ok=False)
    return now, directory


def file_sha256(path: str | Path, *, chunk_bytes: int = HASH_CHUNK_BYTES) -> str:
    """Hex SHA-256 of a file's contents, read in bounded chunks.

    Used both for identity (an enrolled reference is keyed by the digest of its
    audio, so the same bytes must always hash the same way) and for manifest
    verification.
    """
    digest = sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_bytes):
            digest.update(chunk)
    return digest.hexdigest()


def sweep_expired_date_folders(root: str | Path, retention_days: int) -> None:
    """Delete date-named subfolders of ``root`` older than ``retention_days``.

    Transcripts and synthesized speech quote call content, so retention has to stay
    bounded. Two stores sweep before each run rather than on a timer, which needs no
    background task and cannot be missed by a process that exits early.

    Only ``YYYY-MM-DD`` directories are considered: anything else in the store was
    put there by an operator and is left alone, and a removal failure never fails the
    run that triggered the sweep.
    """
    directory = Path(root)
    if not directory.exists():
        return
    today = datetime.now(UTC).date()
    for entry in directory.iterdir():
        if not entry.is_dir():
            continue
        try:
            folder_date = date.fromisoformat(entry.name)
        except ValueError:
            continue
        if (today - folder_date).days > retention_days:
            shutil.rmtree(entry, ignore_errors=True)
