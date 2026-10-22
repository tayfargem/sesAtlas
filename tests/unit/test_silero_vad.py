import sys
import threading
import types

import numpy as np
import pytest

from sa_core.config.models import VadConfig
from sa_core.types import (
    AudioStream,
    SpeechSegment,
)
from sa_core.vad.silero_vad import SileroVoiceActivityDetector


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


def test_silero_create_model_import_error(monkeypatch):
    from sa_core.exceptions import ModelUnavailableError

    monkeypatch.setitem(sys.modules, "silero_vad", None)
    detector = SileroVoiceActivityDetector(VadConfig())
    with pytest.raises(ModelUnavailableError, match="Silero VAD is selected but unavailable"):
        detector._create_model()


def test_silero_create_model_cuda(monkeypatch):
    class FakeCudaModel:
        def __init__(self):
            self.device = "cpu"

        def to(self, device):
            self.device = device
            return self

    fake_module = types.ModuleType("silero_vad")
    fake_module.load_silero_vad = lambda onnx=False: FakeCudaModel()
    monkeypatch.setitem(sys.modules, "silero_vad", fake_module)
    monkeypatch.setattr("sa_core.vad.silero_vad.cuda_is_available", lambda: True)

    detector = SileroVoiceActivityDetector(VadConfig(), device="cuda")
    model = detector._create_model()
    assert detector._use_cuda is True
    assert model.device == "cuda"


def test_silero_acquire_and_release_model():
    class FakeModel:
        def __init__(self):
            self.reset_count = 0

        def reset_states(self):
            self.reset_count += 1

    detector = SileroVoiceActivityDetector(VadConfig())
    fake = FakeModel()
    detector._model = fake
    detector._pool.put(fake)

    # Acquire model from pool
    acquired = detector._acquire_model()
    assert acquired is fake

    # Pool is empty, fallback creates model
    detector._create_model = lambda: FakeModel()
    created = detector._acquire_model()
    assert isinstance(created, FakeModel)

    # Release model resets states
    detector._release_model(acquired)
    assert fake.reset_count == 1
    assert detector._pool.get_nowait() is fake


def test_silero_timestamps_and_detect(monkeypatch):
    from sa_core.exceptions import ModelUnavailableError

    detector = SileroVoiceActivityDetector(VadConfig())
    audio = AudioStream("mono", np.zeros(16000, dtype=np.float32), 16000)

    # Missing torch/silero_vad imports
    monkeypatch.setitem(sys.modules, "silero_vad", None)
    with pytest.raises(ModelUnavailableError, match="Silero VAD dependencies"):
        detector._timestamps(audio, 0.5)

    # Mock torch and silero_vad
    class FakeTensor:
        def to(self, device):
            return self

    fake_torch = types.ModuleType("torch")
    fake_torch.from_numpy = lambda arr: FakeTensor()

    fake_silero = types.ModuleType("silero_vad")
    fake_silero.get_speech_timestamps = lambda tensor, model, **kwargs: [{"start": 0.1, "end": 0.9}]

    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setitem(sys.modules, "silero_vad", fake_silero)
    detector._acquire_model = lambda: types.SimpleNamespace(reset_states=lambda: None)
    detector._use_cuda = True

    segments = detector.detect(audio)
    assert len(segments) == 1
    assert segments[0].start_seconds == 0.1
    assert segments[0].end_seconds == 0.9
