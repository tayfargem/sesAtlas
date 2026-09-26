"""Compatibility shim: this module now lives in :mod:`sa_speaker.embedding.factory`."""

from sa_speaker.embedding.factory import (
    EmbeddingConfig,
    create_embedder,
    resolve_device,
)

__all__ = [
    "EmbeddingConfig",
    "create_embedder",
    "resolve_device",
]
