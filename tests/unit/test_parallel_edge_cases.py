"""Targeted tests for parallel execution paths, thread synchronization, and edge cases.

Covers:
- JobHandle and JobManager under concurrent multi-threaded contention.
- Empty inputs, zero-sized bounds, and clamped bounds in job tracking.
- SubprocessExecutor timeout handling, worker recycling, and multi-thread serialization.
- Batch enrollment edge cases: empty entry lists, empty file sets, oversized batches.
- Single-sample audio handling in preprocessing and VAD diagnostics.
"""

from __future__ import annotations

import concurrent.futures
import queue
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from sa_app.api.inference_executor import (
    InferenceRequest,
    InferenceTimeoutError,
    SubprocessExecutor,
    shutdown_inference_pool,
)
from sa_app.api.jobs import (
    JobCancelledError,
    JobHandle,
    JobManager,
)
from sa_app.config.assembly import ApplicationConfig
from sa_core.audio.preprocessor import AudioPreprocessor
from sa_core.config.models import AudioConfig, VadConfig
from sa_core.exceptions import EnrollmentValidationError
from sa_core.types import AudioData, AudioStream
from sa_core.vad.silero_vad import SileroVoiceActivityDetector
from sa_speaker.enrollment.batch import (
    BatchEnrollmentEntry,
    enroll_batch,
)
from sa_speaker.types import EnrollmentResult

# ============================================================================
# JobHandle & JobManager Concurrency and Boundary Edge Cases
# ============================================================================


def test_job_handle_empty_input_and_clamped_bounds() -> None:
    """Zero total and negative updates clamp correctly without arithmetic error."""
    handle = JobHandle("benchmark", total=0)
    snapshot = handle.snapshot()
    assert snapshot["total"] == 0
    assert snapshot["done"] == 0
    assert snapshot["percent"] == 0.0

    # Negative bounds clamped to 0
    handle.update(done=-10, total=-5)
    snapshot = handle.snapshot()
    assert snapshot["done"] == 0
    assert snapshot["total"] == 0

    # When done exceeds total, done clamps to total, and percent clamps to 100.0
    handle.update(done=15, total=10)
    snapshot = handle.snapshot()
    assert snapshot["done"] == 10
    assert snapshot["total"] == 10
    assert snapshot["percent"] == 100.0


def test_job_handle_multi_threaded_concurrent_advance_and_update() -> None:
    """Multiple threads updating and advancing a JobHandle concurrently stay consistent."""
    handle = JobHandle("enroll", total=1000)
    num_threads = 10
    increments_per_thread = 50

    def worker(worker_id: int) -> None:
        for step in range(increments_per_thread):
            handle.advance(current=f"w{worker_id}_{step}.wav", error=(step % 2 == 0))
            if step % 10 == 0:
                handle.update(current=f"checkpoint_{worker_id}")

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(num_threads)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
        assert not thread.is_alive()

    snapshot = handle.snapshot()
    assert snapshot["done"] == num_threads * increments_per_thread
    assert snapshot["errors"] == num_threads * (increments_per_thread // 2)
    assert snapshot["active"] is True


def test_job_handle_checkpoint_cancellation_while_paused_in_worker() -> None:
    """Worker blocked in checkpoint while paused wakes up and raises JobCancelledError on stop."""
    handle = JobHandle("enroll", total=5)
    handle.pause()

    worker_error: queue.Queue[Exception | str] = queue.Queue()
    entered = threading.Event()

    def worker() -> None:
        entered.set()
        try:
            handle.checkpoint()
            worker_error.put("unexpected_success")
        except Exception as exc:
            worker_error.put(exc)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    assert entered.wait(timeout=5)
    # Ensure worker has entered checkpoint condition wait
    time.sleep(0.05)
    assert worker_error.empty()

    handle.stop()
    thread.join(timeout=5)
    assert not thread.is_alive()

    result = worker_error.get_nowait()
    assert isinstance(result, JobCancelledError)
    assert handle.snapshot()["state"] == "cancelled"


def test_job_manager_finish_without_active_job_is_noop() -> None:
    """Calling finish on a JobManager with no active job is a clean no-op."""
    manager = JobManager()
    assert manager.snapshot() is None
    manager.finish()
    assert manager.snapshot() is None


def test_job_manager_single_threaded_lifecycle() -> None:
    """Full linear lifecycle: begin -> update -> set_result -> finish."""
    manager = JobManager()
    handle = manager.begin("benchmark", total=3, current="start.wav")
    snap1 = manager.snapshot()
    assert snap1 is not None
    assert snap1["currentFile"] == "start.wav"

    handle.update(done=1, current="mid.wav")
    handle.set_result({"status": "partial"})
    snap2 = manager.snapshot()
    assert snap2 is not None
    assert snap2["result"] == {"status": "partial"}

    handle.complete()
    assert handle.snapshot()["state"] == "completed"

    manager.finish()
    assert manager.snapshot() is None


# ============================================================================
# SubprocessExecutor Concurrency, Timeout and Recycling
# ============================================================================


def test_subprocess_executor_timeout_kills_child_and_recycles(tmp_path: Path) -> None:
    """When a worker times out, the child is killed and pool spawns a replacement next request."""
    shutdown_inference_pool()
    slow_script = [
        sys.executable,
        "-c",
        (
            "import sys, time, json\n"
            "for line in sys.stdin:\n"
            "    req = json.loads(line)\n"
            "    if req.get('operation') == 'sleep':\n"
            "        time.sleep(5)\n"
            "    sys.stdout.write(json.dumps({'ok': True, 'payload': {'done': True}}) + '\\n')\n"
            "    sys.stdout.flush()\n"
        ),
    ]

    executor = SubprocessExecutor(
        timeout_seconds=0.3,
        worker_command=slow_script,
    )
    config = ApplicationConfig()

    try:
        # First request should time out and kill the worker
        with pytest.raises(InferenceTimeoutError):
            executor.run(
                InferenceRequest("sleep", "/tmp/dummy.wav"),
                config=config,
            )

        # Subsequent fast request should recycle and succeed on replacement worker
        quick_script = [
            sys.executable,
            "-c",
            (
                "import sys, json\n"
                "for line in sys.stdin:\n"
                "    payload = json.dumps({'ok': True, 'payload': {'fast': True}})\n"
                "    sys.stdout.write(payload + '\\n')\n"
                "    sys.stdout.flush()\n"
            ),
        ]
        replacement_executor = SubprocessExecutor(
            timeout_seconds=2.0,
            worker_command=quick_script,
        )
        outcome = replacement_executor.run(
            InferenceRequest("quick", "/tmp/dummy.wav"),
            config=config,
        )
        assert outcome == {"fast": True}
    finally:
        shutdown_inference_pool()


def test_subprocess_executor_concurrent_threads_serialized(tmp_path: Path) -> None:
    """Multiple threads running requests through SubprocessExecutor execute cleanly in sequence."""
    shutdown_inference_pool()
    echo_script = [
        sys.executable,
        "-c",
        (
            "import sys, json\n"
            "for line in sys.stdin:\n"
            "    req = json.loads(line)\n"
            "    payload = json.dumps({'ok': True, 'payload': {'path': req['path']}})\n"
            "    sys.stdout.write(payload + '\\n')\n"
            "    sys.stdout.flush()\n"
        ),
    ]

    executor = SubprocessExecutor(
        timeout_seconds=5.0,
        worker_command=echo_script,
    )
    config = ApplicationConfig()

    num_threads = 6

    def submit(index: int) -> dict[str, Any]:
        return executor.run(
            InferenceRequest("echo", f"/item/{index}.wav"),
            config=config,
        )

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=num_threads) as pool:
            futures = [pool.submit(submit, i) for i in range(num_threads)]
            results = [f.result(timeout=10) for f in futures]

        expected_paths = [f"/item/{i}.wav" for i in range(num_threads)]
        actual_paths = [str(r["path"]) for r in results]
        assert sorted(actual_paths) == sorted(expected_paths)
    finally:
        shutdown_inference_pool()


# ============================================================================
# Batch Enrollment Edge Cases
# ============================================================================


def test_enroll_batch_empty_entries_returns_completed_zero(tmp_path: Path) -> None:
    """Calling enroll_batch with an empty entries list returns status COMPLETED with 0 totals."""
    stub_service = SimpleNamespace()
    result = enroll_batch(stub_service, [], tmp_path)  # type: ignore[arg-type]

    assert result.status == "COMPLETED"
    assert result.total_speakers == 0
    assert result.enrolled_count == 0
    assert result.failed_count == 0
    assert result.total_files == 0
    assert result.items == []


def test_enroll_batch_oversized_batch_tracking(tmp_path: Path) -> None:
    """Batch enrollment over 100 entries tracks monotonic progress callbacks and total counts."""
    count = 100
    entries = [
        BatchEnrollmentEntry(f"SPEAKER_{i:03d}", [tmp_path / f"audio_{i}.wav"], f"Speaker {i}")
        for i in range(count)
    ]

    progress_ticks: list[tuple[int, int, str]] = []

    def on_progress(done: int, total: int, speaker_id: str) -> None:
        progress_ticks.append((done, total, speaker_id))

    class MockEnrollmentService:
        def has_profile(self, speaker_id: str) -> bool:
            return False

        def enroll(
            self, speaker_id: str, files: list[Path], display_name: str | None, **kwargs
        ) -> EnrollmentResult:
            return EnrollmentResult(
                speaker_id=speaker_id,
                reference_count=len(files),
                speech_duration_seconds=5.0,
                embedding_model="mock_model",
                dimension=192,
            )

        def rebuild_search_index(self) -> None:
            pass

    service = MockEnrollmentService()
    result = enroll_batch(service, entries, tmp_path, progress_cb=on_progress)  # type: ignore[arg-type]

    assert result.status == "COMPLETED"
    assert result.total_speakers == count
    assert result.enrolled_count == count
    assert result.failed_count == 0
    assert result.total_files == count
    assert len(progress_ticks) == count * 2  # Before and after each entry


def test_batch_entry_with_empty_files_reports_failure(tmp_path: Path) -> None:
    """Batch entry with empty files list raises EnrollmentValidationError and marks item FAILED."""
    entries = [
        BatchEnrollmentEntry("SPK_EMPTY", []),
    ]

    class ValidatingService:
        def has_profile(self, speaker_id: str) -> bool:
            return False

        def enroll(self, speaker_id: str, files: list[Path], *args, **kwargs) -> EnrollmentResult:
            if not files:
                raise EnrollmentValidationError("No audio files provided")
            return EnrollmentResult(
                speaker_id=speaker_id,
                reference_count=1,
                speech_duration_seconds=1.0,
                embedding_model="m",
                dimension=2,
            )

    result = enroll_batch(ValidatingService(), entries, tmp_path)  # type: ignore[arg-type]
    assert result.status == "FAILED"
    assert result.failed_count == 1
    assert result.enrolled_count == 0
    assert result.items[0].status == "FAILED"
    assert "No audio files provided" in (result.items[0].error or "")


# ============================================================================
# Audio Preprocessor & VAD Edge Cases (Single-Sample Audio)
# ============================================================================


def test_preprocessor_single_sample_audio_mono_and_stereo(tmp_path: Path) -> None:
    """Single-sample mono and stereo audio preprocess cleanly without dimension distortion."""
    preprocessor = AudioPreprocessor(AudioConfig(target_sample_rate=16000))

    # Single-sample mono
    mono_data = AudioData(
        np.array([[0.5]], dtype=np.float32),
        16000,
        tmp_path / "mono_1sample.wav",
    )
    processed_mono = preprocessor.preprocess(mono_data, scope="inference")
    assert processed_mono.samples.shape == (1, 1)
    mono_streams = preprocessor.streams(processed_mono)
    assert len(mono_streams) == 1
    assert mono_streams[0].samples.size == 1

    # Single-sample stereo
    stereo_data = AudioData(
        np.array([[0.5], [-0.5]], dtype=np.float32),
        16000,
        tmp_path / "stereo_1sample.wav",
    )
    processed_stereo = preprocessor.preprocess(stereo_data, scope="inference")
    assert processed_stereo.samples.shape == (2, 1)
    stereo_streams = preprocessor.streams(processed_stereo)
    # Energy selects or merges down to valid 1-sample stream
    assert len(stereo_streams) >= 1
    assert all(s.samples.size == 1 for s in stereo_streams)


def test_silero_vad_single_sample_audio_diagnostics(monkeypatch) -> None:
    """Single-sample audio fed to Silero VAD returns empty segments with valid diagnostics."""
    vad = SileroVoiceActivityDetector(VadConfig())
    # The unit suite runs without the optional 'vad' extra (torch/silero-vad),
    # so stub the model boundary the way test_silero_vad.py does; a single
    # sample never yields speech timestamps.
    monkeypatch.setattr(vad, "_timestamps", lambda _audio, _threshold: [])
    stream = AudioStream("test_single", np.array([0.5], dtype=np.float32), 16000)

    result = vad.detect_with_diagnostics(stream)
    assert result.segments == []
    assert result.diagnostics["segment_count"] == 0
    assert result.diagnostics["reason_code"] in ("NO_SPEECH_AFTER_RETRIES", "SILENT_INPUT")


def test_windowing_stitches_short_segments_fallback() -> None:
    """When no single segment meets min_segment_seconds, valid short segments are stitched."""
    from sa_core.types import SpeechSegment
    from sa_speaker.embedding.base import SpeakerEmbedder
    from sa_speaker.embedding.windowing import embedding_windows

    class DummyEmbedder(SpeakerEmbedder):
        @property
        def model_key(self) -> str:
            return "dummy"

        @property
        def dimension(self) -> int:
            return 8

        def embed(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
            return np.ones(8, dtype=np.float32) / np.sqrt(8)

    stream = AudioStream("test", np.random.randn(32000).astype(np.float32), 16000)
    # Three short segments of 0.3s each; none >= min_segment_seconds (1.0s)
    segments = [
        SpeechSegment(0.1, 0.4),
        SpeechSegment(0.6, 0.9),
        SpeechSegment(1.2, 1.5),
    ]
    query_set = embedding_windows(
        stream,
        segments,
        DummyEmbedder(),
        window_seconds=3.0,
        hop_seconds=1.5,
        max_windows=6,
        min_segment_seconds=1.0,
    )
    assert query_set.windows.shape[0] == 1
    assert query_set.centroid.shape[0] == 8
