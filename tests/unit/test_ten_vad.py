import sys
import types

import numpy as np
import pytest

from sa_core.config.models import VadConfig
from sa_core.exceptions import ModelUnavailableError
from sa_core.types import AudioStream, SpeechSegment
from sa_core.vad.ten_vad import _FRAME_HOP, TenVadVoiceActivityDetector


def make_ten_vad_module():
    """A fake ``ten_vad`` package whose ``TenVad`` reads a per-frame speech label from
    the frame's first sample (a constant ``>500`` int16 means voiced)."""
    created: list = []

    class TenVad:
        def __init__(self, hop_size=256, threshold=0.5):
            self.hop_size = hop_size
            self.threshold = threshold
            created.append((hop_size, threshold))

        def process(self, frame):
            voiced = int(frame[0]) > 500
            prob = 0.9 if voiced else 0.1
            return prob, int(prob >= self.threshold)

    module = types.ModuleType("ten_vad")
    module.TenVad = TenVad
    module._created = created
    return module


def _framed_signal(labels, *, level=0.6):
    """Build a float signal where each 256-sample frame is constant when labelled voiced."""
    hop = _FRAME_HOP
    out = np.zeros(len(labels) * hop, dtype=np.float32)
    for index, voiced in enumerate(labels):
        if voiced:
            out[index * hop : (index + 1) * hop] = level
    return out


def test_to_int16_rescales_float_samples():
    samples = np.array([-1.0, 0.0, 1.0, 0.5], dtype=np.float32)
    pcm = TenVadVoiceActivityDetector(VadConfig())._to_int16(samples)
    assert pcm.dtype == np.int16
    assert pcm[0] == -32767
    assert pcm[1] == 0
    assert pcm[2] == 32767


def test_frame_flags_thresholds_the_returned_probability():
    labels = [False] * 4 + [True] * 4
    detector = TenVadVoiceActivityDetector(VadConfig())
    vad = make_ten_vad_module().TenVad()
    pcm = detector._to_int16(_framed_signal(labels))
    flags = detector._frame_flags(vad, pcm, 0.5)
    assert list(flags) == labels


def test_flags_to_segments_merges_short_silence_and_drops_short_speech():
    config = VadConfig(min_speech_duration_ms=200, min_silence_duration_ms=100)
    detector = TenVadVoiceActivityDetector(config)
    # 10 silence, 20 speech, a 3-frame gap (< 100 ms, merged), 20 speech, a
    # 10-frame gap (>= 100 ms, closes), a 4-frame blip (< 200 ms, dropped).
    flags = np.array(
        [False] * 10
        + [True] * 20
        + [False] * 3
        + [True] * 20
        + [False] * 10
        + [True] * 4
        + [False] * 5
    )
    segments = detector._flags_to_segments(flags)
    frame_seconds = _FRAME_HOP / 16_000
    assert segments == [SpeechSegment(10 * frame_seconds, 53 * frame_seconds)]


def test_segments_assembles_speech_from_the_model(monkeypatch):
    monkeypatch.setitem(sys.modules, "ten_vad", make_ten_vad_module())
    config = VadConfig(min_speech_duration_ms=200, min_silence_duration_ms=100)
    detector = TenVadVoiceActivityDetector(config)
    labels = [False] * 10 + [True] * 20 + [False] * 3 + [True] * 20 + [False] * 12
    audio = AudioStream("mono", _framed_signal(labels), 16_000)
    segments = detector._segments(audio, 0.5)
    frame_seconds = _FRAME_HOP / 16_000
    assert segments == [SpeechSegment(10 * frame_seconds, 53 * frame_seconds)]


def test_detect_with_diagnostics_reports_ten_provider():
    detector = TenVadVoiceActivityDetector(VadConfig())
    detector._segments = lambda audio, threshold: [SpeechSegment(0.1, 0.9)]
    result = detector.detect_with_diagnostics(
        AudioStream("mono", np.full(16_000, 0.001, dtype=np.float32), 16_000)
    )
    assert result.segments == [SpeechSegment(0.1, 0.9)]
    assert result.diagnostics["provider"] == "ten"
    assert result.diagnostics["thresholds"] == [0.5]
    assert result.diagnostics["retries_attempted"] == 0
    assert result.diagnostics["reason_code"] == "SPEECH_DETECTED"
    assert result.diagnostics["applied_gain_db"] > 0


def test_empty_primary_vad_retries_lower_thresholds(monkeypatch):
    detector = TenVadVoiceActivityDetector(VadConfig())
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


def test_silent_input_does_not_retry(monkeypatch):
    detector = TenVadVoiceActivityDetector(VadConfig())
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


def test_wrong_sample_rate_is_rejected():
    detector = TenVadVoiceActivityDetector(VadConfig())
    with pytest.raises(ModelUnavailableError, match="16000"):
        detector.detect(AudioStream("mono", np.zeros(8_000, dtype=np.float32), 8_000))


def test_missing_package_raises_actionable_error(monkeypatch):
    # A None entry in sys.modules makes ``from ten_vad import TenVad`` raise
    # ImportError deterministically, even if the real package is installed.
    monkeypatch.setitem(sys.modules, "ten_vad", None)
    detector = TenVadVoiceActivityDetector(VadConfig())
    with pytest.raises(ModelUnavailableError, match="ten"):
        detector._create_model()


def test_native_runtime_failure_raises_actionable_error(monkeypatch):
    module = types.ModuleType("ten_vad")

    class BrokenTenVad:
        def __init__(self, hop_size=256, threshold=0.5):
            raise OSError("libc++.so.1: cannot open shared object file")

    module.TenVad = BrokenTenVad
    monkeypatch.setitem(sys.modules, "ten_vad", module)
    detector = TenVadVoiceActivityDetector(VadConfig())
    with pytest.raises(ModelUnavailableError, match="libc\\+\\+"):
        detector._create_model()
