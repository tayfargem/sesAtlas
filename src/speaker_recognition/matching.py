"""Compatibility shim: this module now lives in :mod:`sa_speaker.matching`."""

from sa_speaker.matching import (
    QueryEmbeddingSet,
    ScoreCalibrationConfig,
    SearchConfig,
    SigmoidCalibrationProfile,
    SpeakerReference,
    SpeakerScore,
    calibrate_score,
    cosine_scores,
    hybrid_retrieval_score,
    merge_candidate_terms,
    metric_scores,
    normalize_l2,
    normalize_l2_batch,
    query_from_vector,
    score_speaker,
    simhash_codes,
)

__all__ = [
    "QueryEmbeddingSet",
    "ScoreCalibrationConfig",
    "SearchConfig",
    "SigmoidCalibrationProfile",
    "SpeakerReference",
    "SpeakerScore",
    "calibrate_score",
    "cosine_scores",
    "hybrid_retrieval_score",
    "merge_candidate_terms",
    "metric_scores",
    "normalize_l2",
    "normalize_l2_batch",
    "query_from_vector",
    "score_speaker",
    "simhash_codes",
]
