"""Compatibility shim: this module now lives in :mod:`sa_core.diarization.base`."""

from sa_core.diarization.base import (
    ABC,
    AudioStream,
    DiarizedSegment,
    SpeakerDiarizer,
    abstractmethod,
)

__all__ = [
    "ABC",
    "AudioStream",
    "DiarizedSegment",
    "SpeakerDiarizer",
    "abstractmethod",
]
