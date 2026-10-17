import numpy as np
import pytest

from sa_core.exceptions import SpeakerNotFoundError
from sa_speaker.persistence import SpeakerRepository


def test_repository_upsert_list_delete_and_revision(tmp_path):
    repository = SpeakerRepository(tmp_path / "db.sqlite")
    try:
        start = repository.catalog_revision
        profile = repository.upsert_profile(
            "CUSTOMER_1",
            "Customer",
            "model",
            np.array([1.0, 0.0]),
            2,
            [("a.wav", "abc", 2.0), ("b.wav", "def", 2.2)],
        )
        assert profile.speaker_id == "CUSTOMER_1"
        assert repository.catalog_revision == start + 1
        assert repository.list_profiles("model")[0].dimension == 2
        repository.delete_speaker("CUSTOMER_1")
        assert repository.list_speakers() == []
        with pytest.raises(SpeakerNotFoundError):
            repository.get_profile("CUSTOMER_1", "model")
    finally:
        repository.close()


def test_profiles_from_different_models_remain_separate(tmp_path):
    repository = SpeakerRepository(tmp_path / "db.sqlite")
    try:
        repository.upsert_profile("A", None, "m1", np.array([1, 0]), 2, [])
        repository.upsert_profile("A", None, "m2", np.array([1, 0, 0]), 2, [])
        assert repository.get_profile("A", "m1").dimension == 2
        assert repository.get_profile("A", "m2").dimension == 3
    finally:
        repository.close()


def test_update_display_name_renames_metadata_without_revision_bump(tmp_path):
    repository = SpeakerRepository(tmp_path / "db.sqlite")
    try:
        repository.upsert_profile("A", "Old Name", "m1", np.array([1, 0]), 2, [])
        revision = repository.catalog_revision

        speaker = repository.update_display_name("A", "Yeni İsim")

        assert speaker["display_name"] == "Yeni İsim"
        assert speaker["profile_count"] == 1
        assert repository.catalog_revision == revision
        with pytest.raises(SpeakerNotFoundError):
            repository.update_display_name("missing", "x")
    finally:
        repository.close()


def test_restore_speaker_reactivates_soft_deleted_catalog(tmp_path):
    repository = SpeakerRepository(tmp_path / "db.sqlite")
    try:
        reference, _ = repository.add_reference(
            "A",
            "Ali",
            "m1",
            np.array([1.0, 0.0]),
            audio_sha256="aaa",
            source_name="a.wav",
            recording_id=None,
            channel_index=0,
            speech_duration_seconds=2.0,
            vad_activity_ratio=0.8,
            clipping_ratio=0.0,
            quality_score=0.9,
        )
        repository.delete_speaker("A")
        assert repository.list_speakers() == []
        assert repository.list_references("m1", "A", active_only=False) == []

        repository.restore_speaker("A")

        speakers = repository.list_speakers()
        assert [item["external_id"] for item in speakers] == ["A"]
        kept = repository.list_references("m1", "A", active_only=False)
        assert [item.internal_id for item in kept] == [reference.internal_id]
        with pytest.raises(SpeakerNotFoundError):
            repository.restore_speaker("missing")
    finally:
        repository.close()


def test_delete_reference_removes_single_row_and_reports_missing(tmp_path):
    repository = SpeakerRepository(tmp_path / "db.sqlite")
    try:
        first, _ = repository.add_reference(
            "A",
            "Ali",
            "m1",
            np.array([1.0, 0.0]),
            audio_sha256="aaa",
            source_name="first.wav",
            recording_id=None,
            channel_index=0,
            speech_duration_seconds=2.0,
            vad_activity_ratio=0.8,
            clipping_ratio=0.0,
            quality_score=0.9,
        )
        second, _ = repository.add_reference(
            "A",
            "Ali",
            "m1",
            np.array([0.5, 0.5]),
            audio_sha256="bbb",
            source_name="second.wav",
            recording_id=None,
            channel_index=0,
            speech_duration_seconds=2.1,
            vad_activity_ratio=0.7,
            clipping_ratio=0.0,
            quality_score=0.8,
        )

        repository.delete_reference("A", "m1", first.internal_id)

        remaining = repository.list_references("m1", "A", active_only=False)
        assert [item.internal_id for item in remaining] == [second.internal_id]
        with pytest.raises(SpeakerNotFoundError):
            repository.delete_reference("A", "m1", first.internal_id)
        with pytest.raises(SpeakerNotFoundError):
            repository.delete_reference("other", "m1", second.internal_id)
    finally:
        repository.close()


def test_database_uses_wal_and_busy_timeout(tmp_path):
    repository = SpeakerRepository(tmp_path / "db.sqlite")
    try:
        connection = repository.db.connection
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        busy_timeout = connection.execute("PRAGMA busy_timeout").fetchone()[0]
        assert journal_mode == "wal"
        assert busy_timeout == 5000
    finally:
        repository.close()


def test_corrupt_database_fails_with_actionable_restore_guidance(tmp_path):
    """M8 regression guard: a damaged catalog file surfaces as a typed
    corruption error naming the path, the integrity verdict and the restore
    runbook — not a raw sqlite3.DatabaseError traceback."""
    from sa_core.exceptions import DatabaseCorruptionError

    db_path = tmp_path / "corrupt.sqlite"
    db_path.write_bytes(b"this is definitely not a sqlite database" * 32)

    with pytest.raises(DatabaseCorruptionError, match="backup-and-restore") as raised:
        SpeakerRepository(db_path)

    message = str(raised.value)
    assert str(db_path) in message
    assert "Integrity check:" in message
    assert "could not run" in message  # the probe itself cannot read the garbage


def test_purge_speaker_removes_every_stored_trace(tmp_path):
    """The erasure workflow: purge hard-deletes rows (even soft-deleted ones)
    instead of flagging them, including run history naming the speaker."""
    repository = SpeakerRepository(tmp_path / "db.sqlite")
    try:
        repository.upsert_profile(
            "A", "Ali", "m1", np.array([1.0, 0.0]), 2, [("a.wav", "abc", 2.0)]
        )
        repository.add_reference(
            "A",
            "Ali",
            "m1",
            np.array([1.0, 0.0]),
            audio_sha256="aaa",
            source_name="a.wav",
            recording_id=None,
            channel_index=0,
            speech_duration_seconds=2.0,
            vad_activity_ratio=0.8,
            clipping_ratio=0.0,
            quality_score=0.9,
        )
        repository.start_enrollment_run("run-1", source_kind="files", settings={}, model_key="m1")
        repository.record_enrollment_speaker(
            "run-1", "A", status="ENROLLED", is_new=True, file_count=1
        )
        repository.record_run_warnings("run-1", "A", [("b.wav", "too short")])
        repository.finish_enrollment_run(
            "run-1", total_speakers=1, enrolled_count=1, failed_count=0
        )
        repository.delete_speaker("A")  # the safe sequence: soft delete, review, purge

        summary = repository.purge_speaker("A")

        assert summary["profileCount"] == 1
        assert summary["referenceCount"] == 1
        assert summary["sampleCount"] == 1
        assert summary["runRowCount"] == 1
        assert summary["warningCount"] == 1
        # Gone for good, not flagged: no restore, no listing, no profile.
        assert repository.list_speakers(include_inactive=True) == []
        with pytest.raises(SpeakerNotFoundError):
            repository.get_profile("A", "m1")
        with pytest.raises(SpeakerNotFoundError):
            repository.restore_speaker("A")
        # Run history no longer names the speaker; the run row itself survives.
        assert repository.list_runs_for_speaker("A") == []
        assert (
            repository.db.connection.execute(
                "SELECT COUNT(*) FROM enrollment_runs WHERE id='run-1'"
            ).fetchone()[0]
            == 1
        )
        with pytest.raises(SpeakerNotFoundError):
            repository.purge_speaker("A")
    finally:
        repository.close()
