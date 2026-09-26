"""Compatibility shim: this module now lives in :mod:`sa_speaker.embedding.fake`."""

from sa_speaker.embedding.fake import (
    DeterministicFakeEmbedder,
    normalize_l2,
)

__all__ = [
    "DeterministicFakeEmbedder",
    "normalize_l2",
]
