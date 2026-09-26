"""Compatibility shim: this module now lives in :mod:`sa_core.diarization.sherpa_diarizer`."""

from sa_core.diarization.sherpa_diarizer import (
    Any,
    AudioStream,
    DiarizationConfig,
    DiarizationError,
    DiarizedSegment,
    ModelUnavailableError,
    Path,
    SherpaOnnxDiarizer,
    SpeakerDiarizer,
    verify_model_cache,
)

__all__ = [
    "Any",
    "AudioStream",
    "DiarizationConfig",
    "DiarizationError",
    "DiarizedSegment",
    "ModelUnavailableError",
    "Path",
    "SherpaOnnxDiarizer",
    "SpeakerDiarizer",
    "verify_model_cache",
]
