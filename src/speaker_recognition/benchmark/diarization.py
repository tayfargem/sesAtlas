"""Compatibility shim: this module now lives in :mod:`sa_app.benchmark.diarization`."""

from sa_app.benchmark.diarization import (
    ModelUnavailableError,
    diarization_error_rate,
)

__all__ = [
    "ModelUnavailableError",
    "diarization_error_rate",
]
