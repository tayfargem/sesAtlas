"""Compatibility shim: this module now lives in :mod:`sa_speaker.embedding.windowing`."""

from sa_speaker.embedding.windowing import (
    AudioStream,
    QueryEmbeddingSet,
    SpeakerEmbedder,
    SpeechSegment,
    embedding_windows,
)

__all__ = [
    "AudioStream",
    "QueryEmbeddingSet",
    "SpeakerEmbedder",
    "SpeechSegment",
    "embedding_windows",
]
