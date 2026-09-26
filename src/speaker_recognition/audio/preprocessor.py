"""Compatibility shim: this module now lives in :mod:`sa_core.audio.preprocessor`."""

from sa_core.audio.preprocessor import (
    AudioConfig,
    AudioData,
    AudioPreprocessor,
    AudioSkippedError,
    AudioStream,
    InvalidAudioError,
    Literal,
    Path,
    ProcessingScope,
    gcd,
    resample_poly,
)

__all__ = [
    "AudioConfig",
    "AudioData",
    "AudioPreprocessor",
    "AudioSkippedError",
    "AudioStream",
    "InvalidAudioError",
    "Literal",
    "Path",
    "ProcessingScope",
    "gcd",
    "resample_poly",
]
