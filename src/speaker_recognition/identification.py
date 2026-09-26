"""Compatibility shim: this module now lives in :mod:`sa_speaker.identification`."""

from sa_speaker.identification import (
    IdentificationConfig,
    QueryEmbeddingSet,
    SearchConfig,
    SpeakerCandidate,
    SpeakerIdentifier,
    SpeakerProfile,
    SpeakerReference,
    SpeakerResult,
    SpeakerSearchBackend,
    SpeakerVerifier,
    SpeechSegment,
    VerificationConfig,
    VerificationResult,
    decide_identity,
    query_from_vector,
    score_speaker,
)

__all__ = [
    "IdentificationConfig",
    "QueryEmbeddingSet",
    "SearchConfig",
    "SpeakerCandidate",
    "SpeakerIdentifier",
    "SpeakerProfile",
    "SpeakerReference",
    "SpeakerResult",
    "SpeakerSearchBackend",
    "SpeakerVerifier",
    "SpeechSegment",
    "VerificationConfig",
    "VerificationResult",
    "decide_identity",
    "query_from_vector",
    "score_speaker",
]
