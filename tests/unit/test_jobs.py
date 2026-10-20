import threading
import time

import pytest

from sa_app.api.jobs import (
    JobBusyError,
    JobCancelledError,
    JobHandle,
    JobLimitError,
    JobManager,
)
from sa_app.api.persistent_jobs import JobStore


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
    manager = JobManager(max_writer_jobs=1)
    manager.begin("benchmark", 10)
    with pytest.raises(JobBusyError):
        manager.begin("enroll", 5)
    assert manager.snapshot()["kind"] == "benchmark"
    manager.finish()
    assert manager.snapshot() is None


def test_job_manager_allows_multiple_writer_jobs_up_to_cap():
    manager = JobManager(max_writer_jobs=4)
    handles = [manager.begin("enroll", 5) for _ in range(4)]
    with pytest.raises(JobBusyError):
        manager.begin("benchmark", 10)
    assert len(manager.writer_handles()) == 4
    for handle in handles:
        manager.finish(handle.job_id)
    assert manager.snapshot() is None


def test_begin_infers_the_writer_class_from_the_kind():
    manager = JobManager()
    assert manager.begin("benchmark", 1).job_class == "writer"
    manager.finish()
    assert manager.begin("enroll", 1).job_class == "writer"
    manager.finish()
    assert manager.begin("analysis", 1).job_class == "shared"
    manager.finish()
    with pytest.raises(ValueError, match="Unknown job class"):
        manager.begin("analysis", 1, job_class="other")
    assert manager.snapshot() is None


def test_shared_jobs_run_concurrently_up_to_the_cap():
    manager = JobManager(max_shared_jobs=2)
    first = manager.begin("analysis", 1)
    second = manager.begin("analysis", 1)
    with pytest.raises(JobLimitError):
        manager.begin("analysis", 1)
    assert {job["jobId"] for job in manager.snapshots()} == {first.job_id, second.job_id}
    manager.finish(first.job_id)
    third = manager.begin("analysis", 1)
    manager.finish(second.job_id)
    manager.finish(third.job_id)
    assert manager.snapshot() is None


def test_writer_runs_alongside_shared_jobs_but_not_beyond_writer_cap():
    manager = JobManager(max_writer_jobs=1)
    writer = manager.begin("benchmark", 1, job_class="writer")
    shared = manager.begin("analysis", 1)
    with pytest.raises(JobBusyError):
        manager.begin("enroll", 1)

    # The writer is the primary job and comes first in the full list.
    assert manager.snapshot()["jobId"] == writer.job_id
    assert [job["jobId"] for job in manager.snapshots()] == [writer.job_id, shared.job_id]

    # Finishing the shared job leaves the writer running in its own slot.
    manager.finish(shared.job_id)
    assert manager.snapshot()["jobId"] == writer.job_id
    manager.finish(writer.job_id)
    assert manager.snapshot() is None


def test_get_returns_only_the_requested_running_job():
    manager = JobManager()
    first = manager.begin("analysis", 1)
    second = manager.begin("analysis", 1)
    assert manager.get(first.job_id)["jobId"] == first.job_id
    assert manager.get(second.job_id)["jobId"] == second.job_id
    manager.finish(first.job_id)
    assert manager.get(first.job_id) is None
    assert manager.get(second.job_id)["jobId"] == second.job_id
    manager.finish(second.job_id)


def test_checkpoint_reports_yield_while_parked_at_a_pause():
    handle = JobHandle("benchmark", 5, controllable=True)
    handle.pause()
    # Paused but not parked yet: the owning thread has not reached a checkpoint.
    assert handle.wait_yielded(timeout=0.1) is False

    parked = threading.Event()

    def worker() -> None:
        parked.set()
        handle.checkpoint()

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    assert parked.wait(timeout=5)
    assert handle.wait_yielded(timeout=5) is True

    handle.resume()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert handle.snapshot()["state"] == "running"


def test_job_manager_finish_clears_error_state_for_next_run():
    manager = JobManager()
    handle = manager.begin("enroll", 1)
    handle.fail("boom")
    assert handle.snapshot()["error"] == "boom"
    manager.finish()

    fresh = manager.begin("enroll", 3)
    assert fresh.snapshot()["error"] is None


def test_job_handle_pause_resume_controls_state():
    handle = JobHandle("enroll", 5)
    assert handle.snapshot()["state"] == "running"
    assert handle.snapshot()["paused"] is False

    handle.pause()
    paused = handle.snapshot()
    assert paused["state"] == "paused"
    assert paused["paused"] is True

    handle.resume()
    resumed = handle.snapshot()
    assert resumed["state"] == "running"
    assert resumed["paused"] is False

    handle.stop()
    assert handle.snapshot()["state"] == "cancelled"


def test_job_handle_checkpoint_blocks_while_paused_until_resumed():
    handle = JobHandle("enroll", 2)
    handle.pause()
    outcome: list[object] = []
    entered = threading.Event()

    def worker() -> None:
        entered.set()
        try:
            handle.checkpoint()
            outcome.append("passed")  # pragma: no cover - only after resume
        except Exception as exc:  # pragma: no cover - only on unexpected failure
            outcome.append(exc)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    # Deterministic arrival: the worker is at the checkpoint call, so a short
    # grace window is enough to observe that it did not pass through.
    assert entered.wait(timeout=5), "worker must reach the checkpoint"
    time.sleep(0.05)
    assert outcome == [], "checkpoint must block while the job is paused"
    handle.resume()
    thread.join(timeout=5)
    assert thread.is_alive() is False
    assert outcome == ["passed"]


def test_job_handle_stop_raises_job_cancelled_at_checkpoint():
    handle = JobHandle("enroll", 2)
    handle.checkpoint()  # no-op while running
    handle.stop()
    with pytest.raises(JobCancelledError):
        handle.checkpoint()


def test_job_handle_stop_while_paused_wakes_blocked_checkpoint():
    handle = JobHandle("enroll", 2)
    handle.pause()
    outcome: list[object] = []
    entered = threading.Event()

    def worker() -> None:
        entered.set()
        try:
            handle.checkpoint()
        except Exception as exc:
            outcome.append(exc)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    # The worker is at the checkpoint; stop() sets the cancelled flag and
    # notifies the condition, so the blocked call raises without any polling.
    assert entered.wait(timeout=5), "worker must reach the checkpoint"
    handle.stop()
    thread.join(timeout=5)
    assert len(outcome) == 1
    assert isinstance(outcome[0], JobCancelledError)
    assert handle.snapshot()["state"] == "cancelled"


def test_job_manager_delegates_control_to_active_handle():
    manager = JobManager()
    handle = manager.begin("enroll", 3)
    manager.pause()
    assert handle.snapshot()["state"] == "paused"
    manager.resume()
    assert handle.snapshot()["state"] == "running"
    manager.stop()
    assert handle.snapshot()["state"] == "cancelled"
    manager.finish()

    # Control calls without an active handle are harmless no-ops.
    manager.pause()
    manager.resume()
    manager.stop()
    assert manager.snapshot() is None


def test_job_handle_phase_names_the_counted_unit():
    handle = JobHandle("enroll", 2, "first.wav", phase="upload")
    snapshot = handle.snapshot()
    assert snapshot["phase"] == "upload"
    assert snapshot["total"] == 2
    assert snapshot["done"] == 0

    handle.update(done=1, current="second.wav", phase="upload")
    assert handle.snapshot()["done"] == 1

    handle.update(done=0, total=1, current="Kayıt başlatılıyor…", phase="enroll")
    switched = handle.snapshot()
    assert switched["phase"] == "enroll"
    assert switched["total"] == 1
    assert switched["done"] == 0
    assert switched["percent"] == 0.0


def test_job_handle_phase_defaults_to_empty():
    assert JobHandle("benchmark", 4).snapshot()["phase"] == ""


def test_job_handle_carries_playable_current_audio_url():
    """`currentAudioUrl` follows the file under processing.

    A job that cannot serve its audio (uploads, library batches) never grows
    the field, so the progress card offers no dead player.
    """
    handle = JobHandle("analysis", 2, phase="analyze")
    assert "currentAudioUrl" not in handle.snapshot()

    handle.update(current="alice/one.wav", audio_url="/v1/data-sources/s1/audio?path=a")
    snapshot = handle.snapshot()
    assert snapshot["currentFile"] == "alice/one.wav"
    assert snapshot["currentAudioUrl"] == "/v1/data-sources/s1/audio?path=a"

    # Omitted keeps the last playable file; an empty string clears it.
    handle.update(current="alice/two.wav")
    assert handle.snapshot()["currentAudioUrl"] == "/v1/data-sources/s1/audio?path=a"
    handle.update(current="alice/two.wav", audio_url="")
    assert "currentAudioUrl" not in handle.snapshot()

    handle.advance(current="alice/three.wav", audio_url="/v1/data-sources/s1/audio?path=c")
    assert handle.snapshot()["currentAudioUrl"] == "/v1/data-sources/s1/audio?path=c"


def test_job_handle_controllable_is_opt_in():
    benchmark = JobHandle("benchmark", 4)
    assert benchmark.snapshot()["controllable"] is False

    enroll = JobHandle("enroll", 4, "…", phase="enroll", controllable=True)
    assert enroll.snapshot()["controllable"] is True
    assert enroll.snapshot()["phase"] == "enroll"


def test_job_manager_begin_carries_phase():
    manager = JobManager()
    handle = manager.begin("enroll", 0, "Envanter taranıyor…", phase="enroll")

    assert handle.snapshot()["phase"] == "enroll"
    assert manager.snapshot() is not None
    assert manager.snapshot()["phase"] == "enroll"
    manager.finish()


def test_job_manager_begin_carries_controllable():
    manager = JobManager()
    handle = manager.begin(
        "enroll", 2, "Yüklemeler hazırlanıyor…", phase="upload", controllable=True
    )

    assert handle.snapshot()["controllable"] is True
    assert manager.snapshot() is not None
    assert manager.snapshot()["controllable"] is True
    manager.finish()


def test_job_manager_releases_slot_whose_owner_thread_died():
    manager = JobManager()
    begun = threading.Event()

    def owner() -> None:
        manager.begin("benchmark", 3)
        begun.set()

    thread = threading.Thread(target=owner, daemon=True)
    thread.start()
    assert begun.wait(timeout=5), "owner must reach begin"
    thread.join(timeout=5)
    assert thread.is_alive() is False

    handle = manager.begin("enroll", 1)
    assert handle.snapshot()["kind"] == "enroll"
    manager.finish()


def test_job_manager_keeps_slot_whose_owner_thread_is_alive():
    manager = JobManager(max_writer_jobs=1)
    begun = threading.Event()
    release = threading.Event()

    def owner() -> None:
        manager.begin("benchmark", 3)
        begun.set()
        release.wait(timeout=5)

    thread = threading.Thread(target=owner, daemon=True)
    thread.start()
    assert begun.wait(timeout=5), "owner must reach begin"

    assert manager.snapshot()["kind"] == "benchmark"
    with pytest.raises(JobBusyError):
        manager.begin("enroll", 1)

    release.set()
    thread.join(timeout=5)


def test_job_manager_snapshot_releases_wedged_slot_and_marks_it_failed(tmp_path):
    store = JobStore(tmp_path / "jobs.db")
    manager = JobManager(store)
    begun = threading.Event()
    job_ids: list[str] = []

    def owner() -> None:
        handle = manager.begin("benchmark", 3, request_id="req-wedged")
        job_ids.append(handle.job_id)
        begun.set()

    thread = threading.Thread(target=owner, daemon=True)
    thread.start()
    assert begun.wait(timeout=5), "owner must reach begin"
    thread.join(timeout=5)

    assert manager.snapshot() is None
    snapshot = store.get(job_ids[0])
    assert snapshot is not None
    assert snapshot["state"] == "failed"
    assert snapshot["error"] == "Job was wedged by a dead worker thread and has been released"


def test_job_handle_claim_ownership_is_noop_for_current_owner():
    handle = JobHandle("enroll", 1)
    owner = handle.owner_ident

    handle.claim_ownership()
    handle.claim_ownership()

    assert handle.owner_ident == owner


def test_job_manager_releases_slot_after_handoff_to_dead_worker():
    manager = JobManager(max_writer_jobs=1)
    handle = manager.begin("benchmark", 3)
    claimed = threading.Event()

    def worker() -> None:
        handle.claim_ownership()
        claimed.set()

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    assert claimed.wait(timeout=5), "worker must claim ownership"
    thread.join(timeout=5)
    assert thread.is_alive() is False

    fresh = manager.begin("enroll", 1)
    assert fresh.snapshot()["kind"] == "enroll"
    manager.finish()


def test_job_manager_keeps_slot_while_claimed_worker_is_alive():
    manager = JobManager(max_writer_jobs=1)
    handle = manager.begin("benchmark", 3)
    claimed = threading.Event()
    release = threading.Event()

    def worker() -> None:
        handle.claim_ownership()
        claimed.set()
        release.wait(timeout=5)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    assert claimed.wait(timeout=5), "worker must claim ownership"

    with pytest.raises(JobBusyError):
        manager.begin("enroll", 1)

    release.set()
    thread.join(timeout=5)
    manager.finish()


def test_job_handle_control_calls_on_terminal_states_change_nothing():
    handle = JobHandle("enroll", 1)
    handle.complete()

    handle.pause()
    assert handle.snapshot()["state"] == "completed"
    handle.resume()
    assert handle.snapshot()["state"] == "completed"

    handle.stop()
    handle.stop()
    final = handle.snapshot()
    assert final["state"] == "cancelled"
    assert final["paused"] is False


def test_job_handle_update_with_empty_current_keeps_the_previous_file():
    handle = JobHandle("analysis", 2, current="first.wav")

    handle.update(current="", done=1)

    snapshot = handle.snapshot()
    assert snapshot["currentFile"] == "first.wav"
    assert snapshot["done"] == 1
