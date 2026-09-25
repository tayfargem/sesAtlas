from speaker_recognition.api.jobs import JobManager
from speaker_recognition.api.persistent_jobs import JobStore


def test_job_store_persists_request_correlation_and_completion(tmp_path):
    store = JobStore(tmp_path / "jobs.db")
    manager = JobManager(store)
    handle = manager.begin("benchmark", 2, request_id="req-123")

    handle.advance("one.wav")
    manager.finish()

    snapshot = store.get(handle.job_id)
    assert snapshot is not None
    assert snapshot["requestId"] == "req-123"
    assert snapshot["jobId"] == handle.job_id
    assert snapshot["state"] == "completed"
    assert snapshot["done"] == 1
    assert [item["jobId"] for item in store.list()] == [handle.job_id]


def test_job_store_retains_failed_error_for_durable_reporting(tmp_path):
    store = JobStore(tmp_path / "jobs.db")
    manager = JobManager(store)
    handle = manager.begin("enroll", 1, request_id="req-fail")
    handle.fail("model unavailable")
    manager.finish()

    snapshot = store.get(handle.job_id)
    assert snapshot is not None
    assert snapshot["error"] == "model unavailable"
    assert snapshot["state"] == "failed"
