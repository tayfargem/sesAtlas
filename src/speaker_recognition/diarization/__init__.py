from pathlib import Path

from speaker_recognition.config.models import DiarizationConfig
from speaker_recognition.domain.models import AudioStream, DiarizedSegment

from .base import SpeakerDiarizer


class SingleSpeakerDiarizer(SpeakerDiarizer):
    def diarize(self, audio: AudioStream) -> list[DiarizedSegment]:
        return [DiarizedSegment(0.0, audio.duration_seconds, audio.label)]


class FakeAlternatingDiarizer(SpeakerDiarizer):
    """Deterministic two-speaker timeline used by unit/integration tests."""

    def diarize(self, audio: AudioStream) -> list[DiarizedSegment]:
        middle = audio.duration_seconds / 2
        return [
            DiarizedSegment(0.0, middle, "SPEAKER_00"),
            DiarizedSegment(middle, audio.duration_seconds, "SPEAKER_01"),
        ]


def create_diarizer(config: DiarizationConfig, models_dir: Path) -> SpeakerDiarizer:
    if not config.enabled:
        return SingleSpeakerDiarizer()
    if config.provider == "fake":
        return FakeAlternatingDiarizer()
    from .sherpa_diarizer import SherpaOnnxDiarizer

    return SherpaOnnxDiarizer(config, models_dir)


__all__ = [
    "FakeAlternatingDiarizer",
    "SingleSpeakerDiarizer",
    "SpeakerDiarizer",
    "create_diarizer",
]
