import sys
import threading
import types

import numpy as np

from speaker_recognition.config.models import VadConfig
from speaker_recognition.domain.models import AudioStream, SpeechSegment
from speaker_recognition.vad.silero_vad import SileroVoiceActivityDetector


def test_empty_primary_vad_retries_lower_thresholds_after_leveling(monkeypatch):
    detector = SileroVoiceActivityDetector(VadConfig())
    calls: list[float] = []

    def timestamps(_audio, threshold):
        calls.append(threshold)
        if threshold == 0.30:
            return [SpeechSegment(0.0, 0.5)]
        return []

    monkeypatch.setattr(detector, "_timestamps", timestamps)
    result = detector.detect_with_diagnostics(
        AudioStream("mono", np.full(16_000, 0.001, dtype=np.float32), 16_000)
    )

    assert calls == [0.5, 0.4, 0.3]
    assert result.segments == [SpeechSegment(0.0, 0.5)]
    assert result.diagnostics["retries_attempted"] == 2
    assert result.diagnostics["applied_gain_db"] == 20.0


def test_silent_input_does_not_retry(monkeypatch):
    detector = SileroVoiceActivityDetector(VadConfig())
    calls: list[float] = []

    def timestamps(_audio, threshold):
        calls.append(threshold)
        return []

    monkeypatch.setattr(detector, "_timestamps", timestamps)

    result = detector.detect_with_diagnostics(
        AudioStream("mono", np.zeros(16_000, dtype=np.float32), 16_000)
    )

    assert calls == [0.5]
    assert result.diagnostics["reason_code"] == "SILENT_INPUT"


def test_silero_model_loads_once_under_concurrency(monkeypatch):
    class FakeModel:
        pass

    calls: list[str] = []
    barrier = threading.Barrier(8, timeout=5)

    def fake_load(onnx=True):
        calls.append("load")
        return FakeModel()

    fake_module = types.ModuleType("silero_vad")
    fake_module.load_silero_vad = fake_load
    monkeypatch.setitem(sys.modules, "silero_vad", fake_module)

    detector = SileroVoiceActivityDetector(VadConfig())
    errors: list[BaseException] = []

    def load():
        try:
            barrier.wait()
            detector._load()
        except BaseException as exc:  # pragma: no cover - error path
            errors.append(exc)

    threads = [threading.Thread(target=load) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors
    assert len(calls) == 1
    assert isinstance(detector._model, FakeModel)
