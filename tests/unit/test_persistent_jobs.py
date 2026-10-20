from sa_app.api.jobs import JobManager
from sa_app.api.persistent_jobs import JobStore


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


def test_job_store_retains_result_and_cancelled_terminal_state(tmp_path):
    store = JobStore(tmp_path / "jobs.db")
    manager = JobManager(store)
    completed = manager.begin("analysis", 1, request_id="req-result")
    completed.set_result({"speakers": [{"speakerId": "alice"}]})
    manager.finish()

    completed_snapshot = store.get(completed.job_id)
    assert completed_snapshot is not None
    assert completed_snapshot["state"] == "completed"
    assert completed_snapshot["result"]["speakers"][0]["speakerId"] == "alice"

    cancelled = manager.begin("enroll", 1, request_id="req-cancel")
    cancelled.stop()
    manager.finish()

    cancelled_snapshot = store.get(cancelled.job_id)
    assert cancelled_snapshot is not None
    assert cancelled_snapshot["state"] == "cancelled"

    paused = manager.begin("analysis", 1, request_id="req-paused-failure")
    paused.pause()
    paused.fail("worker failed while paused")
    manager.finish()

    paused_snapshot = store.get(paused.job_id)
    assert paused_snapshot is not None
    assert paused_snapshot["state"] == "failed"


def test_job_store_fail_orphans_marks_running_rows_from_a_dead_process(tmp_path):
    store = JobStore(tmp_path / "jobs.db")
    first = JobManager(store)
    orphan = first.begin("enroll", 1, request_id="req-orphan")

    second = JobManager(store)
    done = second.begin("benchmark", 1, request_id="req-done")
    second.finish()
    assert store.get(done.job_id)["state"] == "completed"

    reaped = store.fail_orphans("Job was interrupted by an application restart")

    assert reaped == 1
    orphaned = store.get(orphan.job_id)
    assert orphaned is not None
    assert orphaned["state"] == "failed"
    assert orphaned["error"] == "Job was interrupted by an application restart"
    assert store.get(done.job_id)["state"] == "completed"


def test_job_store_get_returns_none_for_unknown_id(tmp_path):
    store = JobStore(tmp_path / "jobs.db")

    assert store.get("no-such-job") is None


def test_job_store_fail_orphans_spares_rows_owned_by_a_live_process(tmp_path):
    """A running row whose writer process is still alive belongs to another
    live instance, not to a dead one — reaping it underneath that instance is
    exactly the corruption the single-instance guard exists to prevent."""
    import json
    import subprocess
    import sys

    worker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        store = JobStore(tmp_path / "jobs.db")
        snapshot = json.dumps({"state": "running", "requestId": "req-live", "kind": "enroll"})
        with store._connect() as connection:
            connection.execute(
                """
                INSERT INTO jobs(job_id, request_id, kind, state, created_at,
                                 updated_at, snapshot, owner_pid)
                VALUES ('live-job', 'req-live', 'enroll', 'running', 1.0, 1.0, ?, ?)
                """,
                (snapshot, worker.pid),
            )

        assert store.fail_orphans("restart") == 0
        assert store.get("live-job")["state"] == "running"
    finally:
        worker.kill()
        worker.wait()

    assert store.fail_orphans("restart") == 1
    assert store.get("live-job")["state"] == "failed"


def test_job_store_prunes_oldest_finished_jobs_beyond_retention(tmp_path):
    import time as time_module

    store = JobStore(tmp_path / "jobs.db", retention=2)
    for index in range(4):
        manager = JobManager(store)
        handle = manager.begin("analysis", 1, request_id=f"req-{index}")
        handle.set_result({"index": index})
        manager.finish()
        time_module.sleep(0.01)  # distinct updated_at ordering

    assert [item["requestId"] for item in store.list()] == ["req-3", "req-2"]

    # A running job is never pruned, even beyond the cap.
    manager = JobManager(store)
    running = manager.begin("enroll", 1, request_id="req-running")
    assert store.get(running.job_id) is not None

    # Retention 0 keeps everything.
    unlimited = JobStore(tmp_path / "unbounded.db", retention=0)
    for index in range(3):
        manager = JobManager(unlimited)
        handle = manager.begin("analysis", 1, request_id=f"req-{index}")
        manager.finish()
        time_module.sleep(0.01)
    assert len(unlimited.list()) == 3
