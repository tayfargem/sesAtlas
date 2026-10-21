import sys
import threading
import types

import numpy as np
import pytest

from sa_core.config.models import VadConfig
from sa_core.exceptions import ModelUnavailableError
from sa_core.types import AudioStream, SpeechSegment
from sa_core.vad.firered_vad import FireRedVoiceActivityDetector


def make_firered_module():
    """Build a fake ``fireredvad`` package recording what the backend built."""
    created: list = []

    class FireRedVadConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class FireRedVad:
        def __init__(self, config):
            self.config = config

        @classmethod
        def from_pretrained(cls, model_dir, config=None):
            created.append((model_dir, config))
            return cls(config)

        def detect(self, audio, do_postprocess=True):  # pragma: no cover - unused
            return {"timestamps": []}, None

    module = types.ModuleType("fireredvad")
    module.FireRedVad = FireRedVad
    module.FireRedVadConfig = FireRedVadConfig
    module._created = created
    return module


@pytest.fixture
def model_dir(tmp_path):
    (tmp_path / "cmvn.ark").write_bytes(b"cmvn")
    (tmp_path / "model.pth.tar").write_bytes(b"weights")
    return tmp_path


def test_to_int16_rescales_float_samples():
    samples = np.array([-1.0, 0.0, 1.0, 0.5], dtype=np.float32)
    pcm = FireRedVoiceActivityDetector(VadConfig())._to_int16(samples)
    assert pcm.dtype == np.int16
    assert pcm[0] == -32767
    assert pcm[1] == 0
    assert pcm[2] == 32767


def test_detect_with_diagnostics_reports_firered_provider(model_dir):
    detector = FireRedVoiceActivityDetector(VadConfig(model_dir=model_dir))
    detector._segments = lambda audio, threshold: [SpeechSegment(0.1, 0.9)]
    result = detector.detect_with_diagnostics(
        AudioStream("mono", np.full(16_000, 0.001, dtype=np.float32), 16_000)
    )
    assert result.segments == [SpeechSegment(0.1, 0.9)]
    assert result.diagnostics["provider"] == "firered"
    assert result.diagnostics["thresholds"] == [0.5]
    assert result.diagnostics["retries_attempted"] == 0
    assert result.diagnostics["reason_code"] == "SPEECH_DETECTED"
    # Level audio was boosted, so the gain is applied to the decision copy.
    assert result.diagnostics["applied_gain_db"] > 0


def test_empty_primary_vad_retries_lower_thresholds(monkeypatch, model_dir):
    detector = FireRedVoiceActivityDetector(VadConfig(model_dir=model_dir))
    calls: list[float] = []

    def segments(_audio, threshold):
        calls.append(threshold)
        if threshold == 0.30:
            return [SpeechSegment(0.0, 0.5)]
        return []

    monkeypatch.setattr(detector, "_segments", segments)
    result = detector.detect_with_diagnostics(
        AudioStream("mono", np.full(16_000, 0.001, dtype=np.float32), 16_000)
    )
    assert calls == [0.5, 0.4, 0.3]
    assert result.segments == [SpeechSegment(0.0, 0.5)]
    assert result.diagnostics["retries_attempted"] == 2


def test_silent_input_does_not_retry(monkeypatch, model_dir):
    detector = FireRedVoiceActivityDetector(VadConfig(model_dir=model_dir))
    calls: list[float] = []

    def segments(_audio, threshold):
        calls.append(threshold)
        return []

    monkeypatch.setattr(detector, "_segments", segments)
    result = detector.detect_with_diagnostics(
        AudioStream("mono", np.zeros(16_000, dtype=np.float32), 16_000)
    )
    assert calls == [0.5]
    assert result.diagnostics["reason_code"] == "SILENT_INPUT"


def test_wrong_sample_rate_is_rejected(model_dir):
    detector = FireRedVoiceActivityDetector(VadConfig(model_dir=model_dir))
    with pytest.raises(ModelUnavailableError, match="16000"):
        detector.detect(AudioStream("mono", np.zeros(8_000, dtype=np.float32), 8_000))


def test_missing_snapshot_raises_actionable_error(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "fireredvad", make_firered_module())
    detector = FireRedVoiceActivityDetector(VadConfig(model_dir=tmp_path))
    with pytest.raises(ModelUnavailableError, match="download_models.py fireredvad"):
        detector._create_model(0.5)


def test_missing_package_raises_actionable_error(model_dir, monkeypatch):
    # ``None`` in sys.modules makes ``import fireredvad`` raise ImportError even
    # when the package is installed, so the test is deterministic either way.
    monkeypatch.setitem(sys.modules, "fireredvad", None)
    detector = FireRedVoiceActivityDetector(VadConfig(model_dir=model_dir))
    with pytest.raises(ModelUnavailableError, match="firered"):
        detector._create_model(0.5)


def test_create_model_maps_config_to_firered_config(monkeypatch, model_dir):
    module = make_firered_module()
    monkeypatch.setitem(sys.modules, "fireredvad", module)
    detector = FireRedVoiceActivityDetector(
        VadConfig(
            model_dir=model_dir,
            threshold=0.4,
            min_speech_duration_ms=200,
            min_silence_duration_ms=150,
            smooth_window_size=3,
        )
    )
    detector._create_model(0.4)
    created_path, config = module._created[0]
    assert created_path == str(model_dir)
    assert config.kwargs["speech_threshold"] == 0.4
    assert config.kwargs["smooth_window_size"] == 3
    assert config.kwargs["min_speech_frame"] == 20
    assert config.kwargs["min_silence_frame"] == 15


def test_model_loads_once_under_concurrency(monkeypatch, model_dir):
    module = make_firered_module()
    monkeypatch.setitem(sys.modules, "fireredvad", module)
    barrier = threading.Barrier(8, timeout=5)
    detector = FireRedVoiceActivityDetector(VadConfig(model_dir=model_dir))
    errors: list[BaseException] = []

    def load():
        try:
            barrier.wait()
            detector._model_for(0.5)
        except BaseException as exc:  # pragma: no cover - error path
            errors.append(exc)

    threads = [threading.Thread(target=load) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors
    assert len(module._created) == 1
