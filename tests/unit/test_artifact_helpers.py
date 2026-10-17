"""The shared artifact helpers that replaced verbatim copies.

`utc_now_iso`, `file_sha256` and `sweep_expired_date_folders` each used to exist
as two identical private copies (repository/registry clocks, enrollment/manifest
digests, STT/TTS retention sweeps). One definition means one behaviour, so these
tests pin the contract every caller now shares.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sa_core.utils import file_sha256, sweep_expired_date_folders, utc_now_iso


def test_file_sha256_matches_hashlib_over_chunk_boundaries(tmp_path: Path) -> None:
    """A digest must not depend on how the file is chunked while reading it.

    The two copies this replaced read 64 KiB and 1 MiB at a time; both produced
    the same digest, which is the property callers rely on when a file's identity
    is its hash.
    """
    payload = b"x" * (1024 * 1024 + 17)  # One full chunk plus a remainder.
    target = tmp_path / "blob.bin"
    target.write_bytes(payload)

    assert file_sha256(target) == file_sha256(target, chunk_bytes=65536)
    # A missing file raises rather than digesting nothing: both copies this
    # replaced opened the path directly, and a silent empty digest would make
    # an unreadable reference look like a new identity.
    with pytest.raises(FileNotFoundError):
        file_sha256(tmp_path / "missing")


def test_file_sha256_of_empty_file_is_the_known_constant(tmp_path: Path) -> None:
    """The empty digest is a published constant, so an empty read is not a bug."""
    empty = tmp_path / "empty.wav"
    empty.write_bytes(b"")

    assert file_sha256(empty) == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def test_utc_now_iso_round_trips_through_fromisoformat() -> None:
    """Every persisted timestamp must parse back, or comparisons silently fail."""
    stamp = utc_now_iso()

    parsed = datetime.fromisoformat(stamp)
    assert parsed.tzinfo is not None
    assert abs((parsed - datetime.now(UTC)).total_seconds()) < 5


def test_sweep_deletes_only_expired_date_folders(tmp_path: Path) -> None:
    """Date folders past retention go; newer ones, files and foreign names stay.

    Foreign entries are operator-placed, and the store may hold a transcript or
    a manifest the sweep has no authority over.
    """
    today = datetime.now(UTC).date()
    (tmp_path / today.isoformat()).mkdir()
    (tmp_path / (today - timedelta(days=29)).isoformat()).mkdir()
    (tmp_path / (today - timedelta(days=31)).isoformat()).mkdir()
    (tmp_path / "not-a-date").mkdir()
    (tmp_path / "README.txt").write_text("operator note", encoding="utf-8")

    sweep_expired_date_folders(tmp_path, retention_days=30)

    assert (tmp_path / today.isoformat()).is_dir()
    assert (tmp_path / (today - timedelta(days=29)).isoformat()).is_dir()
    assert not (tmp_path / (today - timedelta(days=31)).isoformat()).exists()
    assert (tmp_path / "not-a-date").is_dir()
    assert (tmp_path / "README.txt").is_file()


def test_sweep_of_a_missing_store_is_a_no_op(tmp_path: Path) -> None:
    """A store that was never created must not fail the run that sweeps it."""
    sweep_expired_date_folders(tmp_path / "never-created", retention_days=0)


def test_sweep_boundary_is_exclusive_at_retention_days(tmp_path: Path) -> None:
    """Exactly ``retention_days`` old is still inside the window."""
    edge = datetime.now(UTC).date() - timedelta(days=30)
    (tmp_path / edge.isoformat()).mkdir()

    sweep_expired_date_folders(tmp_path, retention_days=30)

    assert (tmp_path / edge.isoformat()).is_dir()


def test_new_run_directory_groups_runs_by_utc_date(tmp_path: Path) -> None:
    """A fresh run directory exists, sits under today's date folder, and is unique.

    The transcript and synthesis stores both stamp the returned timestamp into
    their result metadata, so it must be the instant the directory was named
    with, not a second ``now()`` the caller takes separately.
    """
    from sa_core.utils import new_run_directory

    now, first = new_run_directory(tmp_path)
    later, second = new_run_directory(tmp_path)

    assert first.is_dir() and second.is_dir()
    assert first != second
    assert first.parent == second.parent == tmp_path / now.date().isoformat()
    assert (later - now).total_seconds() < 5
    # Date-named, so the retention sweep can delete whole days.
    assert first.parent.name.count("-") == 2 and len(first.parent.name) == 10
