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
