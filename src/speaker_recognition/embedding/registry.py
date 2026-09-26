"""Compatibility shim: this module now lives in :mod:`sa_speaker.embedding.registry`."""

from sa_speaker.embedding.registry import (
    describe_embedding_model,
    known_embedding_models,
)

__all__ = [
    "describe_embedding_model",
    "known_embedding_models",
]
