"""Compatibility shim: this module now lives in :mod:`sa_speaker.search.base`."""

from sa_speaker.search.base import (
    CandidateSearchBackend,
    QueryEmbeddingSet,
    SearchConfig,
    SpeakerCandidate,
    SpeakerProfile,
    SpeakerReference,
    SpeakerSearchBackend,
    query_from_vector,
    score_speaker,
)

__all__ = [
    "CandidateSearchBackend",
    "QueryEmbeddingSet",
    "SearchConfig",
    "SpeakerCandidate",
    "SpeakerProfile",
    "SpeakerReference",
    "SpeakerSearchBackend",
    "query_from_vector",
    "score_speaker",
]
