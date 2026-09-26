"""Compatibility shim: this module now lives in :mod:`sa_core.audio.analysis`."""

from sa_core.audio.analysis import (
    AudioLevelDiagnostics,
    AudioStream,
    VadRobustnessConfig,
    analyze_audio_level,
    asdict,
    dataclass,
    replace,
    vad_levelled_copy,
)

__all__ = [
    "AudioLevelDiagnostics",
    "AudioStream",
    "VadRobustnessConfig",
    "analyze_audio_level",
    "asdict",
    "dataclass",
    "replace",
    "vad_levelled_copy",
]
