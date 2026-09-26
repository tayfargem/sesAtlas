"""Compatibility shim: this module now lives in :mod:`sa_stt.factory`."""

from sa_stt.factory import (
    ModelUnavailableError,
    create_transcription_service,
)

__all__ = [
    "ModelUnavailableError",
    "create_transcription_service",
]
