"""Compatibility shim: this module now lives in :mod:`sa_core.audio.loader`."""

from sa_core.audio.loader import (
    AudioData,
    InvalidAudioError,
    Path,
    load_audio,
)

__all__ = [
    "AudioData",
    "InvalidAudioError",
    "Path",
    "load_audio",
]
