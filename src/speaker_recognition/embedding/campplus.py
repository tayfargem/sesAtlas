"""Compatibility shim: this module now lives in :mod:`sa_speaker.embedding.campplus`."""

from sa_speaker.embedding.campplus import (
    CampPlusEmbedder,
    ModelUnavailableError,
    normalize_l2,
    verify_model_cache,
)

__all__ = [
    "CampPlusEmbedder",
    "ModelUnavailableError",
    "normalize_l2",
    "verify_model_cache",
]
