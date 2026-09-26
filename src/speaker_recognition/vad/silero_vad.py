"""Compatibility shim: this module now lives in :mod:`sa_core.vad.silero_vad`."""

from sa_core.vad.silero_vad import (
    AudioStream,
    ModelUnavailableError,
    SileroVoiceActivityDetector,
    SpeechSegment,
    VadConfig,
    VadDetectionResult,
    VoiceActivityDetector,
    vad_levelled_copy,
)

__all__ = [
    "AudioStream",
    "ModelUnavailableError",
    "SileroVoiceActivityDetector",
    "SpeechSegment",
    "VadConfig",
    "VadDetectionResult",
    "VoiceActivityDetector",
    "vad_levelled_copy",
]
