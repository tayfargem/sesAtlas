import pytest

from speaker_recognition.api.jobs import JobBusyError, JobHandle, JobManager


def test_job_handle_snapshot_reports_progress_and_staleness():
    handle = JobHandle("benchmark", 4)

    first = handle.snapshot()
    assert first["active"] is True
    assert first["total"] == 4
    assert first["done"] == 0
    assert first["percent"] == 0.0

    handle.update(done=2, current="a.wav")
    snapshot = handle.snapshot()
    assert snapshot["done"] == 2
    assert snapshot["percent"] == 50.0
    assert snapshot["currentFile"] == "a.wav"

    for _ in range(2):
        handle.advance(error=True)
    final = handle.snapshot()
    assert final["done"] == 4
    assert final["errors"] == 2
    assert final["elapsedSeconds"] >= 0
    assert final["lastUpdateAgeSeconds"] >= 0


def test_job_manager_allows_single_job_and_reports_busy():
    manager = JobManager()
    manager.begin("benchmark", 10)
    with pytest.raises(JobBusyError):
        manager.begin("enroll", 5)
    assert manager.snapshot()["kind"] == "benchmark"
    manager.finish()
    assert manager.snapshot() is None


def test_job_manager_finish_clears_error_state_for_next_run():
    manager = JobManager()
    handle = manager.begin("enroll", 1)
    handle.fail("boom")
    assert handle.snapshot()["error"] == "boom"
    manager.finish()

    fresh = manager.begin("enroll", 3)
    assert fresh.snapshot()["error"] is None
