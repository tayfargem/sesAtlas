"""Compatibility shim: this module now lives in :mod:`sa_stt.engines`."""

from sa_stt.engines import (
    FasterWhisperTurkishEngine,
    ModelUnavailableError,
    NoisyWhisperTurkishEngine,
    TranscriptionError,
    Wav2VecTurkishEngine,
    resolve_device,
)

__all__ = [
    "FasterWhisperTurkishEngine",
    "ModelUnavailableError",
    "NoisyWhisperTurkishEngine",
    "TranscriptionError",
    "Wav2VecTurkishEngine",
    "resolve_device",
]
