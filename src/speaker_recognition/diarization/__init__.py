"""Compatibility shim: this module now lives in :mod:`sa_core.diarization`."""

from sa_core.diarization import (
    AudioStream,
    DiarizationConfig,
    DiarizedSegment,
    FakeAlternatingDiarizer,
    Path,
    SingleSpeakerDiarizer,
    SpeakerDiarizer,
    create_diarizer,
)

__all__ = [
    "AudioStream",
    "DiarizationConfig",
    "DiarizedSegment",
    "FakeAlternatingDiarizer",
    "Path",
    "SingleSpeakerDiarizer",
    "SpeakerDiarizer",
    "create_diarizer",
]
