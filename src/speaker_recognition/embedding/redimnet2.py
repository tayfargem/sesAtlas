"""Compatibility shim: this module now lives in :mod:`sa_speaker.embedding.redimnet2`."""

from sa_speaker.embedding.redimnet2 import (
    ModelUnavailableError,
    RedimNet2Embedder,
    normalize_l2,
    verify_model_cache,
)

__all__ = [
    "ModelUnavailableError",
    "RedimNet2Embedder",
    "normalize_l2",
    "verify_model_cache",
]
