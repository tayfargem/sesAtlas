from dataclasses import dataclass, field
from functools import lru_cache
from math import exp

import numpy as np

from speaker_recognition.config.models import ScoreCalibrationConfig, SearchConfig
from speaker_recognition.domain.models import QueryEmbeddingSet, SpeakerReference
from speaker_recognition.utils.normalization import normalize_l2, normalize_l2_batch


@lru_cache(maxsize=16)
def _projection(dimension: int, bits: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed + dimension * 104729)
    matrix = rng.standard_normal((bits, dimension), dtype=np.float32)
    return normalize_l2_batch(matrix)


def simhash_codes(vectors: np.ndarray, bits: int = 256, seed: int = 1701) -> np.ndarray:
    value = np.asarray(vectors, dtype=np.float32)
    if value.ndim == 1:
        value = value.reshape(1, -1)
    normalized = normalize_l2_batch(value)
    binary = normalized @ _projection(normalized.shape[1], bits, seed).T >= 0
    return np.ascontiguousarray(np.packbits(binary, axis=1, bitorder="little"))


def cosine_scores(queries: np.ndarray, references: np.ndarray) -> np.ndarray:
    return normalize_l2_batch(queries) @ normalize_l2_batch(references).T


def metric_scores(
    queries: np.ndarray,
    references: np.ndarray,
    metric: str,
    config: SearchConfig,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    cosine = np.clip(cosine_scores(queries, references), -1.0, 1.0)
    components: dict[str, np.ndarray] = {"cosine": cosine}
    if metric == "cosine":
        return cosine, components
    if metric == "l2":
        l2_distance = np.sqrt(np.maximum(0.0, 2.0 - 2.0 * cosine))
        l2_similarity = 1.0 - l2_distance / 2.0
        components.update({"l2_distance": l2_distance, "l2": l2_similarity})
        return l2_similarity, components

    query_codes = simhash_codes(queries, config.simhash_bits, config.simhash_seed)
    reference_codes = simhash_codes(references, config.simhash_bits, config.simhash_seed)
    xor = np.bitwise_xor(query_codes[:, None, :], reference_codes[None, :, :])
    distances = np.unpackbits(xor, axis=2, bitorder="little").sum(axis=2)
    hamming = 1.0 - distances.astype(np.float32) / float(config.simhash_bits)
    components["hamming"] = hamming
    if metric == "hamming":
        return hamming, components

    hybrid = (
        config.hybrid.cosine_weight * ((cosine + 1.0) / 2.0)
        + config.hybrid.hamming_weight * hamming
    )
    components["hybrid"] = hybrid
    return hybrid, components


@dataclass(slots=True)
class SpeakerScore:
    score: float
    reference_evidence: float
    centroid_evidence: float
    components: dict[str, float] = field(default_factory=dict)


def _aggregate_matrix(
    matrix: np.ndarray,
    query_weights: np.ndarray,
    top_m: int,
    reference_weights: np.ndarray | None = None,
) -> float:
    count = min(top_m, matrix.shape[1])
    n_refs = matrix.shape[1]
    top_indices = np.argpartition(matrix, n_refs - count, axis=1)[:, -count:]
    top_scores = np.take_along_axis(matrix, top_indices, axis=1)
    if reference_weights is not None and reference_weights.size == n_refs:
        top_ref_weights = np.take_along_axis(
            reference_weights[None, :], top_indices, axis=1
        )
        weight_sums = top_ref_weights.sum(axis=1, keepdims=True)
        weight_sums = np.maximum(weight_sums, 1e-10)
        per_query = (top_scores * top_ref_weights).sum(axis=1) / weight_sums.ravel()
    else:
        per_query = top_scores.mean(axis=1)
    weights = np.asarray(query_weights, dtype=np.float32)
    if weights.size != per_query.size or float(weights.sum()) <= 0:
        weights = np.ones(per_query.size, dtype=np.float32)
    return float(np.average(per_query, weights=weights))


def score_speaker(
    query: QueryEmbeddingSet,
    profile_centroid: np.ndarray,
    references: list[SpeakerReference],
    metric: str,
    config: SearchConfig,
) -> SpeakerScore:
    if not references:
        raise ValueError("Speaker scoring requires at least one active reference")
    reference_matrix = np.stack([item.embedding for item in references])
    _, matrices = metric_scores(query.windows, reference_matrix, metric, config)
    _, centroid_matrices = metric_scores(
        query.centroid.reshape(1, -1), profile_centroid.reshape(1, -1), metric, config
    )
    ref_quality = np.array(
        [
            ref.quality_score
            * min(ref.speech_duration_seconds / 10.0, 1.0)
            * (1.0 - ref.clipping_ratio)
            for ref in references
        ],
        dtype=np.float32,
    )
    ref_quality_sum = float(ref_quality.sum())
    if ref_quality_sum > 0:
        ref_quality = ref_quality / ref_quality_sum * len(ref_quality)
    reference_evidence = _aggregate_matrix(
        matrices[metric], query.weights, config.rerank_top_m, ref_quality
    )
    centroid_evidence = float(centroid_matrices[metric][0, 0])
    final = (
        config.reference_evidence_weight * reference_evidence
        + config.centroid_evidence_weight * centroid_evidence
    )
    final = calibrate_score(final, config.score_calibration)
    component_values: dict[str, float] = {}
    for name, matrix in matrices.items():
        reference_value = _aggregate_matrix(
            matrix, query.weights, config.rerank_top_m, ref_quality
        )
        centroid_value = float(centroid_matrices[name][0, 0])
        component_values[name] = (
            config.reference_evidence_weight * reference_value
            + config.centroid_evidence_weight * centroid_value
        )
    return SpeakerScore(final, reference_evidence, centroid_evidence, component_values)


def calibrate_score(score: float, config: ScoreCalibrationConfig) -> float:
    if not config.enabled:
        return score
    return 1.0 / (1.0 + exp(-(config.sigmoid_a * score + config.sigmoid_b)))


def query_from_vector(vector: np.ndarray) -> QueryEmbeddingSet:
    value = normalize_l2(vector)
    return QueryEmbeddingSet(value, value.reshape(1, -1), np.ones(1, dtype=np.float32))
