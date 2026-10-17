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


# ============================================================================
# Multi-Job Scheduling, CUDA Batching & Intra-Job Parallelism Regression Tests
# ============================================================================


def test_job_manager_multi_writer_and_set_limits() -> None:
    """JobManager supports configurable multi-writer concurrency, set_limits, and submit."""
    from sa_app.api.jobs import JobBusyError, JobManager

    manager = JobManager(max_shared_jobs=4, max_writer_jobs=3)
    handles = [manager.begin("enrollment", 10, job_class="writer") for _ in range(3)]
    assert len(manager.writer_handles()) == 3

    with pytest.raises(JobBusyError):
        manager.begin("benchmark", 5, job_class="writer")

    manager.set_limits(max_shared_jobs=8, max_writer_jobs=4)
    fourth = manager.begin("benchmark", 5, job_class="writer")
    assert len(manager.writer_handles()) == 4

    fut = manager.submit(lambda x: x + 1, 41)
    assert fut.result(timeout=5.0) == 42

    for h in [*handles, fourth]:
        manager.finish(h.job_id)
    manager.shutdown()


def test_silero_vad_cuda_device_and_instance_pool(monkeypatch) -> None:
    """SileroVoiceActivityDetector resolves CUDA device and pools model instances across threads."""
    vad = SileroVoiceActivityDetector(VadConfig(), device="cuda")
    created = 0
    create_lock = threading.Lock()

    def fake_create():
        nonlocal created
        with create_lock:
            created += 1
            return {"id": created}

    monkeypatch.setattr(vad, "_create_model", fake_create)
    b1 = vad._acquire_model()
    b2 = vad._acquire_model()
    vad._release_model(b1)
    vad._release_model(b2)
    b3 = vad._acquire_model()
    vad._release_model(b3)
    assert created == 2


def test_sherpa_diarizer_cuda_provider_and_pool(monkeypatch, tmp_path: Path) -> None:
    """SherpaOnnxDiarizer selects CUDA provider when available and pools pipelines."""
    from sa_core.config.models import DiarizationConfig
    from sa_core.diarization.sherpa_diarizer import (
        SherpaOnnxDiarizer,
        _resolve_onnx_provider,
    )

    diarizer = SherpaOnnxDiarizer(DiarizationConfig(enabled=True), tmp_path, device="cuda")
    fake_ort = SimpleNamespace(
        get_available_providers=lambda: ["CUDAExecutionProvider", "CPUExecutionProvider"]
    )
    monkeypatch.setitem(sys.modules, "onnxruntime", fake_ort)
    assert _resolve_onnx_provider("cuda") == "cuda"

    created = 0

    def fake_build():
        nonlocal created
        created += 1
        return SimpleNamespace(id=created), SimpleNamespace(id=created)

    monkeypatch.setattr(diarizer, "_build_pipeline", fake_build)
    p1 = diarizer._acquire_pipeline()
    p2 = diarizer._acquire_pipeline()
    diarizer._release_pipeline(p1)
    diarizer._release_pipeline(p2)
    p3 = diarizer._acquire_pipeline()
    diarizer._release_pipeline(p3)
    assert created == 2


def test_embedders_variable_length_batching(monkeypatch, tmp_path: Path) -> None:
    """CampPlus, ECAPA, and ReDimNet2 batch variable-length waveforms and preserve order."""
    from sa_speaker.embedding.campplus import CampPlusEmbedder
    from sa_speaker.embedding.ecapa import EcapaEmbedder
    from sa_speaker.embedding.redimnet2 import RedimNet2Embedder

    class FakeTensor:
        def __init__(self, arr: np.ndarray):
            self.arr = np.asarray(arr, dtype=np.float32)

        def to(self, _dev: str) -> FakeTensor:
            return self

        def detach(self) -> FakeTensor:
            return self

        def cpu(self) -> FakeTensor:
            return self

        def numpy(self) -> np.ndarray:
            return self.arr

    fake_torch = SimpleNamespace(
        from_numpy=lambda a: FakeTensor(a),
        inference_mode=threading.Lock,
    )
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    waveforms = [
        np.ones(8000, dtype=np.float32) * 0.1,
        np.ones(16000, dtype=np.float32) * 0.2,
        np.ones(12000, dtype=np.float32) * 0.3,
    ]

    # ReDimNet2 variable-length batching
    redim = RedimNet2Embedder(tmp_path, "b2", "cpu", batch_size=2)
    batch_calls: list[int] = []

    def fake_redim_model(tensor: FakeTensor) -> FakeTensor:
        batch_calls.append(tensor.arr.shape[0])
        out = np.zeros((tensor.arr.shape[0], 8), dtype=np.float32)
        for i in range(tensor.arr.shape[0]):
            out[i, 0] = float(tensor.arr[i, 0])
            out[i, 1] = 1.0
        return FakeTensor(out)

    monkeypatch.setattr(redim, "_load", lambda: fake_redim_model)
    redim_out = redim.embed_batch(waveforms, 16000)
    assert redim_out.shape == (3, 8)
    assert batch_calls == [2, 1]
    assert redim_out[0, 0] < redim_out[1, 0] < redim_out[2, 0]

    # ECAPA variable-length batching
    ecapa = EcapaEmbedder(tmp_path, "cpu", batch_size=2)
    ecapa_calls: list[int] = []

    class FakeClassifier:
        def encode_batch(self, tensor: FakeTensor, wav_lens: Any = None) -> FakeTensor:
            ecapa_calls.append(tensor.arr.shape[0])
            out = np.zeros((tensor.arr.shape[0], 8), dtype=np.float32)
            for i in range(tensor.arr.shape[0]):
                out[i, 0] = float(tensor.arr[i, 0])
                out[i, 1] = 1.0
            return FakeTensor(out)

    monkeypatch.setattr(ecapa, "_load", lambda: FakeClassifier())
    ecapa_out = ecapa.embed_batch(waveforms, 16000)
    assert ecapa_out.shape == (3, 8)
    assert ecapa_calls == [2, 1]
    assert ecapa_out[0, 0] < ecapa_out[1, 0] < ecapa_out[2, 0]

    # CampPlus variable-length batching
    camp = CampPlusEmbedder(tmp_path, "cpu", batch_size=2)
    camp_calls: list[int] = []

    def fake_infer_chunk(_inf: Any, chunk: list[np.ndarray]) -> np.ndarray:
        camp_calls.append(len(chunk))
        out = np.zeros((len(chunk), 8), dtype=np.float32)
        for i, arr in enumerate(chunk):
            out[i, 0] = float(arr[0])
            out[i, 1] = 1.0
        return out

    monkeypatch.setattr(camp, "_load", lambda: "fake_inf")
    monkeypatch.setattr(camp, "_infer_chunk", fake_infer_chunk)
    camp_out = camp.embed_batch(waveforms, 16000)
    assert camp_out.shape == (3, 8)
    assert camp_calls == [2, 1]
    assert camp_out[0, 0] < camp_out[1, 0] < camp_out[2, 0]


def test_emotion2vec_predict_batch_chunks_by_batch_size(monkeypatch, tmp_path: Path) -> None:
    """Emotion2VecEmotionAnalyzer.predict_batch chunks waveforms by batch_size."""
    from sa_emotion.emotion2vec import Emotion2VecEmotionAnalyzer

    analyzer = Emotion2VecEmotionAnalyzer(tmp_path, "cpu", batch_size=2)
    generate_calls: list[int] = []

    class FakeModel:
        def generate(self, input, **kwargs):
            generate_calls.append(len(input))
            return [{"labels": ["neutral", "happy"], "scores": [0.8, 0.2]} for _ in input]

    monkeypatch.setattr(analyzer, "_load", lambda: FakeModel())
    waves = [np.zeros(4000, dtype=np.float32) for _ in range(5)]
    results = analyzer.predict_batch(waves, 16000)
    assert len(results) == 5
    assert generate_calls == [2, 2, 1]
    assert all(r["neutral"] == pytest.approx(0.8) for r in results)


def test_faiss_search_gpu_transfer_and_fallback(monkeypatch, tmp_path: Path) -> None:
    """FaissSearchBackend transfers index to GPU when use_gpu=True and falls back cleanly."""
    import sa_speaker.search.faiss_search as faiss_mod
    from sa_speaker.config import FaissConfig, SearchConfig
    from sa_speaker.search.faiss_search import FaissSearchBackend

    transferred: list[Any] = []

    def fake_to_gpu(res: Any, dev: int, idx: Any) -> str:
        transferred.append((res, dev, idx))
        return "gpu_idx"

    fake_faiss = SimpleNamespace(
        IndexFlatIP=lambda d: "cpu_idx",
        IndexFlatL2=lambda d: "cpu_idx",
        IndexIDMap2=lambda idx: idx,
        IndexBinaryFlat=lambda b: "bin_idx",
        IndexBinaryIDMap2=lambda idx: idx,
        StandardGpuResources=lambda: "gpu_res",
        index_cpu_to_gpu=fake_to_gpu,
        index_gpu_to_cpu=lambda idx: "cpu_idx_back",
    )
    monkeypatch.setattr(faiss_mod, "_import_faiss", lambda: fake_faiss)
    cfg = SearchConfig(faiss=FaissConfig(use_gpu=True))
    backend = FaissSearchBackend(tmp_path / "idx.faiss", "test_model", 8, config=cfg)
    assert backend._maybe_to_gpu("cpu_idx") == "gpu_idx"
    assert ("gpu_res", 0, "cpu_idx") in transferred
    assert backend._maybe_to_cpu("gpu_idx") == "cpu_idx_back"

    # Fallback when GPU resources are unavailable
    no_gpu_faiss = SimpleNamespace(
        IndexFlatIP=lambda d: "cpu_idx",
        IndexFlatL2=lambda d: "cpu_idx",
        IndexIDMap2=lambda idx: idx,
        IndexBinaryFlat=lambda b: "bin_idx",
        IndexBinaryIDMap2=lambda idx: idx,
    )
    monkeypatch.setattr(faiss_mod, "_import_faiss", lambda: no_gpu_faiss)
    fallback_backend = FaissSearchBackend(tmp_path / "idx2.faiss", "test_model", 8, config=cfg)
    assert fallback_backend._maybe_to_gpu("cpu_idx") == "cpu_idx"


def test_intra_job_parallel_enroll_batch_and_analysis_and_benchmark(
    monkeypatch, tmp_path: Path
) -> None:
    """enroll_batch, run_analysis_batch, and _run_rows execute in parallel and preserve order."""
    import sa_app.api.workflows as workflows_mod
    from sa_app.api.jobs import JobHandle
    from sa_app.api.workflows import run_analysis_batch
    from sa_app.benchmark.runner import _run_rows

    # 1. Parallel enroll_batch
    entries = [
        BatchEnrollmentEntry(f"SPK_{i:02d}", [tmp_path / f"{i}.wav"], f"Speaker {i}")
        for i in range(8)
    ]
    rebuilt = 0
    seen_threads: set[int] = set()
    lock = threading.Lock()

    class ParallelServiceStub:
        config = SimpleNamespace(workers=4)

        def has_profile(self, speaker_id: str) -> bool:
            return False

        def enroll(self, speaker_id: str, files: list[Path], display_name: str | None, **kwargs):
            with lock:
                seen_threads.add(threading.get_ident())
            time.sleep(0.01)
            return EnrollmentResult(
                speaker_id=speaker_id,
                reference_count=len(files),
                speech_duration_seconds=4.0,
                embedding_model="test",
                dimension=8,
            )

        def rebuild_search_index(self) -> None:
            nonlocal rebuilt
            rebuilt += 1

    ticks: list[tuple[int, int, str]] = []
    batch_res = enroll_batch(
        ParallelServiceStub(),  # type: ignore[arg-type]
        entries,
        tmp_path,
        progress_cb=lambda d, t, c: ticks.append((d, t, c)),
    )
    assert batch_res.enrolled_count == 8
    assert [item.speaker_id for item in batch_res.items] == [e.speaker_id for e in entries]
    assert rebuilt == 1
    assert len(ticks) == 16
    assert len(seen_threads) >= 2

    # 2. Parallel run_analysis_batch
    handle = JobHandle("analysis", 6, controllable=True)
    analysis_entries = [(f"file_{i}.wav", tmp_path / f"file_{i}.wav") for i in range(6)]
    monkeypatch.setattr(
        workflows_mod,
        "execute_request",
        lambda _state, req: {"file": req.filename, "score": 0.9},
    )
    state = SimpleNamespace(
        config=SimpleNamespace(api=SimpleNamespace(intra_job_workers=3)),
    )
    analysis_res = run_analysis_batch(state, handle, analysis_entries, "identify")  # type: ignore[arg-type]
    assert analysis_res["completed"] == 6
    assert [r["file"] for r in analysis_res["results"]] == [f"file_{i}.wav" for i in range(6)]

    # 3. Parallel benchmark _run_rows
    bench_rows = [
        {"speaker_id": f"SPK_{i}", "path": f"row_{i}.wav", "is_known": "true"} for i in range(6)
    ]
    runtime = SimpleNamespace(
        config=SimpleNamespace(api=SimpleNamespace(intra_job_workers=3)),
        pipeline=SimpleNamespace(
            process=lambda path: SimpleNamespace(
                speakers=[
                    SimpleNamespace(
                        identity=f"SPK_{path.split('_')[1].split('.')[0]}",
                        decision="MATCH",
                        reason="MATCH",
                        similarity=0.95,
                        candidates=[],
                        speech_duration_seconds=2.0,
                    )
                ]
            )
        ),
        embedder=SimpleNamespace(model_key="test"),
        repository=SimpleNamespace(list_profiles=lambda mk: []),
    )
    bench_report = _run_rows(runtime, bench_rows)  # type: ignore[arg-type]
    assert bench_report["files"] == 6
    assert bench_report["top1Accuracy"] == 1.0


def test_enrollment_runs_honor_the_intra_job_workers_knob(monkeypatch, tmp_path: Path) -> None:
    """The settings-screen worker knob reaches enrollment runs, not just analysis.

    Enrollment used to fall back to ``enrollment.workers`` alone because no
    app-layer caller passed ``max_workers``, so tuning ``api.intra_job_workers``
    changed nothing for the enroll jobs started from the UI or the JSON API.
    """
    import sa_app.api.workflows as workflows_mod

    captured: dict[str, Any] = {}

    def fake_enroll_batch(_service, entries, _source, **kwargs):
        captured.update(kwargs)
        return {"items": [entry.speaker_id for entry in entries]}

    monkeypatch.setattr(workflows_mod, "enroll_batch", fake_enroll_batch)
    monkeypatch.setattr(
        workflows_mod,
        "entries_from_gsm_directory",
        lambda *args, **kwargs: [SimpleNamespace(speaker_id="SPK_90")],
    )
    monkeypatch.setattr(workflows_mod, "filter_entries_by_phones", lambda entries, _sel: entries)
    config = SimpleNamespace(
        api=SimpleNamespace(allowed_data_roots=[tmp_path], intra_job_workers=3),
        enrollment=SimpleNamespace(
            gsm_use_channel_sides=False,
            gsm_extract_roles=False,
            gsm_max_correlation=0,
            gsm_min_channel_energy=0.0,
            gsm_customer_label="c",
            gsm_cc_label="cc",
        ),
    )
    handle = JobHandle("enroll", 1, controllable=True)
    runtime = SimpleNamespace(enrollment=SimpleNamespace(preprocessor=object(), vad=object()))

    result = workflows_mod.run_gsm_enroll(config, runtime, {"directory": str(tmp_path)}, handle)

    assert captured["max_workers"] == 3
    assert result == {"items": ["SPK_90"]}
