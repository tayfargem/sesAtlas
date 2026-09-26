"""Compatibility shim: this module now lives in :mod:`sa_speaker.search.faiss_search`."""

from sa_speaker.search.faiss_search import (
    EmbeddingDimensionMismatchError,
    FaissSearchBackend,
    ModelUnavailableError,
    QueryEmbeddingSet,
    SearchConfig,
    SearchIndexMismatchError,
    SpeakerProfile,
    SpeakerReference,
    hybrid_retrieval_score,
    merge_candidate_terms,
    normalize_l2_batch,
    simhash_codes,
)

__all__ = [
    "EmbeddingDimensionMismatchError",
    "FaissSearchBackend",
    "ModelUnavailableError",
    "QueryEmbeddingSet",
    "SearchConfig",
    "SearchIndexMismatchError",
    "SpeakerProfile",
    "SpeakerReference",
    "hybrid_retrieval_score",
    "merge_candidate_terms",
    "normalize_l2_batch",
    "simhash_codes",
]
