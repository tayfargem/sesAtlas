from pathlib import Path

from sa_core.config.models import DiarizationConfig
from sa_core.types import AudioStream, DiarizedSegment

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


def create_diarizer(
    config: DiarizationConfig,
    models_dir: Path,
    *,
    device: str = "auto",
    num_threads: int = 4,
) -> SpeakerDiarizer:
    if not config.enabled:
        return SingleSpeakerDiarizer()
    if config.provider == "fake":
        return FakeAlternatingDiarizer()
    if config.provider == "pyannote":
        from .pyannote_diarizer import PyAnnoteDiarizer

        return PyAnnoteDiarizer(config, models_dir, device=device, num_threads=num_threads)
    if config.provider == "nemo":
        from .nemo_diarizer import NemoDiarizer

        return NemoDiarizer(config, models_dir, device=device, num_threads=num_threads)
    from .sherpa_diarizer import SherpaOnnxDiarizer

    return SherpaOnnxDiarizer(config, models_dir, device=device, num_threads=num_threads)


__all__ = [
    "FakeAlternatingDiarizer",
    "SingleSpeakerDiarizer",
    "SpeakerDiarizer",
    "create_diarizer",
]
