"""Compatibility shim: this module now lives in :mod:`sa_speaker.search.numpy_search`."""

from sa_speaker.search.numpy_search import (
    EmbeddingDimensionMismatchError,
    NumPySearchBackend,
    QueryEmbeddingSet,
    SearchConfig,
    SpeakerProfile,
    SpeakerReference,
    hybrid_retrieval_score,
    merge_candidate_terms,
    metric_scores,
)

__all__ = [
    "EmbeddingDimensionMismatchError",
    "NumPySearchBackend",
    "QueryEmbeddingSet",
    "SearchConfig",
    "SpeakerProfile",
    "SpeakerReference",
    "hybrid_retrieval_score",
    "merge_candidate_terms",
    "metric_scores",
]
