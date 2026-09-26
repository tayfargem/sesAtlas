"""Compatibility shim: this module now lives in :mod:`sa_speaker.embedding`."""

from sa_speaker.embedding import (
    SpeakerEmbedder,
    create_embedder,
)

__all__ = [
    "SpeakerEmbedder",
    "create_embedder",
]
