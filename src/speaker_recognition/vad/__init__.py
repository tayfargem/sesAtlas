"""Compatibility shim: this module now lives in :mod:`sa_core.vad`."""

from sa_core.vad import (
    AudioStream,
    PassThroughVad,
    SpeechSegment,
    VadConfig,
    VoiceActivityDetector,
    create_vad,
)

__all__ = [
    "AudioStream",
    "PassThroughVad",
    "SpeechSegment",
    "VadConfig",
    "VoiceActivityDetector",
    "create_vad",
]
