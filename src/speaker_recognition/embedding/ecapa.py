"""Compatibility shim: this module now lives in :mod:`sa_speaker.embedding.ecapa`."""

from sa_speaker.embedding.ecapa import (
    EcapaEmbedder,
    ModelUnavailableError,
    normalize_l2,
    verify_model_cache,
)

__all__ = [
    "EcapaEmbedder",
    "ModelUnavailableError",
    "normalize_l2",
    "verify_model_cache",
]
