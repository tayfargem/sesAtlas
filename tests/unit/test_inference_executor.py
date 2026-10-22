"""Unit tests for the inference executor and its outcome mapping.

The SubprocessExecutor mapping is exercised with injected ``-c`` scripts that
speak the worker's newline-JSON protocol, so the tests stay fast and
deterministic (no real worker spawn with model weights).
"""

from __future__ import annotations

import os
import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
from config_factory import updated

from sa_app.api import inference_executor as executor_module
from sa_app.api.inference_executor import (
    InferenceCrashError,
    InferenceRequest,
    InferenceTimeoutError,
    InlineExecutor,
    SubprocessExecutor,
    create_inference_executor,
    shutdown_inference_pool,
)
from sa_app.api.inference_worker import run_operation
from sa_app.config.assembly import ApplicationConfig
from sa_app.resources import THREAD_ENV_VARS
from sa_core.exceptions import (
    AudioSkippedError,
    InvalidAudioError,
    ModelUnavailableError,
    NoSpeechDetectedError,
    SearchIndexMismatchError,
    SpeakerNotFoundError,
)
from sa_core.types import (
    DiarizedSegment,
    StageTiming,
)
from sa_emotion.types import EmotionSummary
from sa_speaker.types import (
    ProcessingResult,
    SpeakerResult,
)
from sa_stt import STTResult, TranscriptSegment


def _request(**overrides) -> InferenceRequest:
    fields = {"operation": "diarize", "path": "/tmp/unused.wav"}
    fields.update(overrides)
    return InferenceRequest(**fields)


def _script(body: str) -> list[str]:
    return [sys.executable, "-c", body]


@pytest.fixture(autouse=True)
def _isolated_pool():
    shutdown_inference_pool()
    yield
    shutdown_inference_pool()


def _run(
    worker_command: list[str],
    timeout: float = 30,
    request: InferenceRequest | None = None,
    config: ApplicationConfig | None = None,
):
    executor = SubprocessExecutor(timeout_seconds=timeout, worker_command=worker_command)
    return executor.run(request or _request(), config=config or ApplicationConfig())


def _serve_once(outcome: str) -> str:
    return (
        "import json,sys; sys.stdin.readline(); "
        f"sys.stdout.write(json.dumps({outcome}) + '\\n'); sys.stdout.flush()"
    )


def test_subprocess_success_payload_passthrough():
    payload = _run(_script(_serve_once("{'ok': True, 'payload': {'identity': 'A'}}")))
    assert payload == {"identity": "A"}


def test_subprocess_domain_error_reraised():
    with pytest.raises(InvalidAudioError, match="bad audio"):
        _run(
            _script(
                _serve_once(
                    "{'ok': False, 'error': {'type': 'InvalidAudioError', 'message': 'bad audio'}}"
                )
            )
        )


def test_subprocess_nospeech_diagnostics_preserved():
    with pytest.raises(NoSpeechDetectedError) as caught:
        _run(
            _script(
                _serve_once(
                    "{'ok': False, 'error': {'type': 'NoSpeechDetectedError', "
                    "'message': 'silence', 'diagnostics': {'energy': 0.1}}}"
                )
            )
        )
    assert caught.value.diagnostics == {"energy": 0.1}


def test_subprocess_unknown_error_treated_as_crash():
    with pytest.raises(InferenceCrashError, match="RuntimeError"):
        _run(
            _script(
                _serve_once("{'ok': False, 'error': {'type': 'RuntimeError', 'message': 'boom'}}")
            )
        )


def test_subprocess_malformed_json_retires_worker():
    with pytest.raises(InferenceCrashError, match="invalid JSON"):
        _run(
            _script(
                "import sys; sys.stdin.readline(); "
                "sys.stdout.write('not-valid-json-response\\n'); sys.stdout.flush()"
            )
        )


def test_subprocess_hard_crash_without_output():
    with pytest.raises(InferenceCrashError):
        _run(_script("import os; os._exit(3)"))


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals only")
def test_subprocess_signal_death_described():
    with pytest.raises(InferenceCrashError, match="SIGSEGV"):
        _run(_script("import os; os.kill(os.getpid(), 11)"))


def test_subprocess_timeout_kills_child():
    with pytest.raises(InferenceTimeoutError, match="0.3s timeout"):
        _run(_script("import time; time.sleep(30)"), timeout=0.3)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX zombie detection only")
def test_kill_reaps_the_child_process():
    from sa_app.api.inference_executor import _WarmWorker

    worker = _WarmWorker(_script("import time; time.sleep(30)"), ApplicationConfig())
    try:
        pid = worker._proc.pid
        worker.kill()
        # A reaped child can no longer be waited on; a zombie can.
        with pytest.raises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)
    finally:
        worker.shutdown()


def test_speaker_not_found_maps_to_domain_error_not_crash():
    """S1-2 regression guard: domain errors outside the old hardcoded map
    (SpeakerNotFoundError and friends) used to be wrapped as
    InferenceCrashError (503 INFERENCE_CRASH) while the inline executor
    mapped them to their typed status code, and the wrap also recycled a
    healthy worker. Every SpeakerRecognitionError subclass must reraise.
    """
    with pytest.raises(SpeakerNotFoundError, match="no active profile"):
        _run(
            _script(
                _serve_once(
                    "{'ok': False, 'error': {'type': 'SpeakerNotFoundError', "
                    "'message': 'no active profile'}}"
                )
            )
        )


def test_domain_error_attributes_survive_the_roundtrip():
    """Typed attributes (skip code, index-mismatch reason) are serialized by
    the worker and restored on the reconstructed exception."""
    with pytest.raises(AudioSkippedError) as skipped:
        _run(
            _script(
                _serve_once(
                    "{'ok': False, 'error': {'type': 'AudioSkippedError', "
                    "'message': 'too short', 'code': 'TOO_SHORT'}}"
                )
            )
        )
    assert skipped.value.code == "TOO_SHORT"
    with pytest.raises(SearchIndexMismatchError) as mismatch:
        _run(
            _script(
                _serve_once(
                    "{'ok': False, 'error': {'type': 'SearchIndexMismatchError', "
                    "'message': 'index diverged', 'reason': 'catalog_divergence'}}"
                )
            )
        )
    assert mismatch.value.reason == SearchIndexMismatchError.CATALOG_DIVERGENCE


def test_dead_pool_worker_is_recycled_for_the_next_request():
    command = _script(_SERVING_COUNTER)

    assert _run(command)["served"] == 1
    with executor_module._pool_lock:
        worker = executor_module._pool._free[0]
    assert worker is not None
    worker.kill()
    deadline = time.monotonic() + 10
    while worker.alive and time.monotonic() < deadline:
        time.sleep(0.05)
    assert worker.alive is False

    # The pool notices the dead worker, shuts it down and spawns a replacement
    # that answers from a fresh counter.
    assert _run(command)["served"] == 1


def test_repeatedly_dead_worker_reports_kept_dying(monkeypatch):
    shutdowns: list[str] = []

    class DeadWorker:
        def __init__(self, worker_command, config):  # type: ignore[no-untyped-def]
            self.command = tuple(worker_command)

        @property
        def alive(self) -> bool:
            return False

        @property
        def retired(self) -> bool:
            return False

        def idle_for(self) -> float:
            return 0.0

        def run(self, request, *, timeout_seconds):  # type: ignore[no-untyped-def]
            raise AssertionError("a dead worker must never serve a request")

        def shutdown(self) -> None:
            shutdowns.append("shutdown")

    monkeypatch.setattr(executor_module, "_WarmWorker", DeadWorker)
    with pytest.raises(InferenceCrashError, match="kept dying"):
        executor_module._warm_run(
            _request(),
            config=ApplicationConfig(),
            timeout_seconds=5,
            worker_command=["unused"],
            idle_seconds=900,
            max_workers=2,
        )
    assert shutdowns == ["shutdown", "shutdown"]


def test_exit_and_signal_descriptions():
    assert executor_module._describe_exit(3) == "exit code 3"
    assert executor_module._describe_exit(-11) == "SIGSEGV"


_SERVING_COUNTER = (
    "import json,sys\n"
    "count = 0\n"
    "for line in sys.stdin:\n"
    "    count += 1\n"
    "    sys.stdout.write(json.dumps({'ok': True, 'payload': {'served': count}}) + '\\n')\n"
    "    sys.stdout.flush()\n"
)


def test_subprocess_reuses_one_warm_worker_across_requests():
    command = _script(_SERVING_COUNTER)

    assert _run(command)["served"] == 1
    assert _run(command)["served"] == 2
    assert _run(command)["served"] == 3


_SERVING_DELAYED = (
    "import json,sys,time\n"
    "count = 0\n"
    "for line in sys.stdin:\n"
    "    count += 1\n"
    "    time.sleep(0.4)\n"
    "    sys.stdout.write(json.dumps({'ok': True, 'payload': {'served': count}}) + '\\n')\n"
    "    sys.stdout.flush()\n"
)


def _run_concurrently(executor: SubprocessExecutor, count: int) -> list[dict]:
    results: list[dict] = []
    failures: list[Exception] = []

    def run_one() -> None:
        try:
            results.append(executor.run(_request(), config=ApplicationConfig()))
        except Exception as exc:  # noqa: BLE001 - reported as a failure list
            failures.append(exc)

    threads = [threading.Thread(target=run_one) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not failures, failures
    return results


def test_pool_serves_concurrent_requests_on_separate_children():
    """With a worker budget of two, overlapping requests get two children."""
    executor = SubprocessExecutor(worker_command=_script(_SERVING_DELAYED), max_workers=2)

    results = _run_concurrently(executor, 2)

    # Each child answered its own first request instead of queueing on one.
    assert sorted(item["served"] for item in results) == [1, 1]


def test_pool_bounds_concurrency_to_the_worker_budget():
    """A budget of one serializes overlapping requests on a single child."""
    executor = SubprocessExecutor(worker_command=_script(_SERVING_DELAYED), max_workers=1)

    results = _run_concurrently(executor, 2)

    assert sorted(item["served"] for item in results) == [1, 2]


def test_subprocess_recycles_worker_when_the_config_changes():
    command = _script(_SERVING_COUNTER)
    first = ApplicationConfig()
    second = ApplicationConfig().model_copy(
        update={"api": ApplicationConfig().api.model_copy(update={"max_upload_bytes": 12345})}
    )

    assert _run(command, config=first)["served"] == 1
    assert _run(command, config=second)["served"] == 1
    assert _run(command, config=first)["served"] == 1


def test_subprocess_shutdown_restarts_the_worker():
    command = _script(_SERVING_COUNTER)

    assert _run(command)["served"] == 1
    shutdown_inference_pool()
    assert _run(command)["served"] == 1


def test_selector_honors_config():
    inline_config = ApplicationConfig()
    inline_config = updated(inline_config, api={"inference_executor": "inline"})
    inline = create_inference_executor(inline_config, services=lambda: None)
    assert isinstance(inline, InlineExecutor)
    default = ApplicationConfig()
    subprocess_executor = create_inference_executor(default, services=lambda: None)
    assert isinstance(subprocess_executor, SubprocessExecutor)
    assert subprocess_executor.timeout_seconds == default.api.inference_timeout_seconds
    assert subprocess_executor.idle_seconds == default.api.inference_worker_idle_seconds


def test_child_env_thread_budget_inherit_then_enforce():
    executor = SubprocessExecutor()
    auto = ApplicationConfig()
    inherited = executor._child_env(auto)
    # Auto mode keeps whatever the parent process applied.
    assert all(inherited.get(name) == os.environ.get(name) for name in THREAD_ENV_VARS)
    auto = auto.model_copy(update={"api": auto.api.model_copy(update={"thread_budget": 4})})
    enforced = executor._child_env(auto)
    expected = {name: "4" for name in THREAD_ENV_VARS}
    assert {name: enforced[name] for name in THREAD_ENV_VARS} == expected


# ---------------------------------------------------------------------------
# Worker dispatch table (shared by inline mode and the subprocess worker).
# ---------------------------------------------------------------------------


class _StubPipeline:
    def __init__(self, speakers: list[SpeakerResult]):
        self._speakers = speakers

    def identify_metrics(self, path, metrics):  # type: ignore[no-untyped-def]
        return [SpeakerResult("A", "A", "accepted", 0.9, 0.5, metric=metric) for metric in metrics]

    def process(self, path, metric=None):  # type: ignore[no-untyped-def]
        return ProcessingResult(
            file="x.wav",
            sample_rate=16000,
            channel_mode="mono",
            vad_enabled=True,
            diarization_enabled=False,
            embedding_model="fake",
            search_backend="numpy",
            speakers=self._speakers,
            timing=StageTiming(),
        )

    def verify(self, path, speaker_id, metric=None):  # type: ignore[no-untyped-def]
        return SpeakerResult(speaker_id, speaker_id, "accepted", 0.9, 0.5, metric=metric)

    def diarize(self, path):  # type: ignore[no-untyped-def]
        return [DiarizedSegment(0.0, 1.0, "A")]

    def embed_file(self, path):  # type: ignore[no-untyped-def]
        return np.ones(4, dtype=np.float32)


class _StubRuntime:
    def __init__(
        self,
        speakers=None,
        emotion=None,
        transcription=None,  # type: ignore[no-untyped-def]
    ):
        self.pipeline = _StubPipeline(speakers or [_speaker()])
        self.embedder = SimpleNamespace(model_key="fake_model")
        self.emotion = emotion
        self.transcription = transcription


def _speaker() -> SpeakerResult:
    return SpeakerResult("A", "A", "accepted", 0.9, 0.5)


def test_dispatch_identify_metrics():
    payload = run_operation("identify_metrics", _StubRuntime(), "a.wav")
    assert [item["metric"] for item in payload["results"]] == [
        "hybrid",
        "cosine",
        "l2",
        "hamming",
    ]


def test_dispatch_identify_single_speaker():
    payload = run_operation("identify", _StubRuntime(), "a.wav")
    assert payload["identity"] == "A"


def test_dispatch_identify_rejects_multiple_speakers():
    runtime = _StubRuntime(speakers=[_speaker(), _speaker()])
    with pytest.raises(InvalidAudioError):
        run_operation("identify", runtime, "a.wav")


def test_dispatch_verify_requires_speaker_id():
    with pytest.raises(ValueError, match="speakerId"):
        run_operation("verify", _StubRuntime(), "a.wav")
    payload = run_operation("verify", _StubRuntime(), "a.wav", speaker_id="A")
    assert payload["identity"] == "A"


def test_dispatch_emotion_and_transcribe_unavailable():
    with pytest.raises(ModelUnavailableError, match="disabled"):
        run_operation("emotion", _StubRuntime(), "a.wav")
    with pytest.raises(ModelUnavailableError, match="disabled"):
        run_operation("transcribe", _StubRuntime(), "a.wav")


def test_dispatch_transcribe_serializes_result_and_artifacts():
    result = STTResult(
        text="merhaba",
        segments=[TranscriptSegment(0.0, 1.2, "merhaba", 0.9)],
        language="tr",
        model_name="fake",
    )
    transcription = SimpleNamespace(
        transcribe=lambda path, source_name: (result, {"transcript": "out.json"})
    )
    payload = run_operation(
        "transcribe", _StubRuntime(transcription=transcription), "a.wav", filename="a.wav"
    )
    assert payload["transcript"]["text"] == "merhaba"
    assert payload["transcript"]["segments"][0]["startSeconds"] == 0.0
    assert payload["transcript"]["segments"][0]["confidence"] == 0.9
    assert payload["artifacts"] == {"transcript": "out.json"}


def test_dispatch_emotion_enabled():
    emotion = SimpleNamespace(
        analyze_audio=lambda path, channel_mode=None: EmotionSummary(
            dominant_emotion="neutral",
            dominant_emotion_score=0.5,
            emotion_scores={},
            dominant_sentiment="neutral",
            sentiment_scores={},
        )
    )
    payload = run_operation("emotion", _StubRuntime(emotion=emotion), "a.wav")
    assert payload["dominantEmotion"] == "neutral"


def test_dispatch_process_includes_emotion_when_available():
    emotion = SimpleNamespace(
        analyze_audio=lambda path, channel_mode=None: EmotionSummary(
            dominant_emotion="happy",
            dominant_emotion_score=0.6,
            emotion_scores={"happy": 0.6},
            dominant_sentiment="positive",
            sentiment_scores={},
        )
    )
    payload = run_operation("process", _StubRuntime(emotion=emotion), "a.wav")
    assert payload["emotion"]["dominantEmotion"] == "happy"
    assert payload["warnings"] == []


def test_dispatch_diarize_and_embed():
    payload = run_operation("diarize", _StubRuntime(), "a.wav")
    assert payload["segments"][0]["speakerLabel"] == "A"
    embedded = run_operation("embed", _StubRuntime(), "a.wav", include_embedding=True)
    assert embedded["dimension"] == 4
    assert isinstance(embedded["embedding"], list)


def test_dispatch_unsupported_operation():
    with pytest.raises(ValueError, match="Unsupported operation"):
        run_operation("nope", _StubRuntime(), "a.wav")
