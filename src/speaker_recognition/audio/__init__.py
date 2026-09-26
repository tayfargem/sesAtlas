"""Compatibility shim: this module now lives in :mod:`sa_core.audio`."""

from sa_core.audio import (
    AudioLevelDiagnostics,
    AudioPreprocessor,
    analyze_audio_level,
    load_audio,
    vad_levelled_copy,
)

__all__ = [
    "AudioLevelDiagnostics",
    "AudioPreprocessor",
    "analyze_audio_level",
    "load_audio",
    "vad_levelled_copy",
]
