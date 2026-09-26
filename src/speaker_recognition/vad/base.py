"""Compatibility shim: this module now lives in :mod:`sa_core.vad.base`."""

from sa_core.vad.base import (
    ABC,
    AudioStream,
    SpeechSegment,
    VadDetectionResult,
    VoiceActivityDetector,
    abstractmethod,
)

__all__ = [
    "ABC",
    "AudioStream",
    "SpeechSegment",
    "VadDetectionResult",
    "VoiceActivityDetector",
    "abstractmethod",
]
