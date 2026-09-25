from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from math import exp
from threading import RLock

import numpy as np

from speaker_recognition.config.models import (
    ScoreCalibrationConfig,
    SearchConfig,
    SigmoidCalibrationProfile,
)
from speaker_recognition.domain.models import QueryEmbeddingSet, SpeakerReference
from speaker_recognition.utils.normalization import normalize_l2, normalize_l2_batch


@lru_cache(maxsize=16)
def _projection(dimension: int, bits: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed + dimension * 104729)
    matrix = rng.standard_normal((bits, dimension), dtype=np.float32)
    return normalize_l2_batch(matrix)


_simhash_cache: dict[tuple[bytes, int, int, tuple[int, ...]], np.ndarray] = {}
_simhash_cache_lock = RLock()
_SIMHASH_CACHE_MAX = 256


def simhash_codes(vectors: np.ndarray, bits: int = 256, seed: int = 1701) -> np.ndarray:
    value = np.asarray(vectors, dtype=np.float32)
    if value.ndim == 1:
        value = value.reshape(1, -1)
    cache_key = (value.tobytes(), bits, seed, value.shape)
    with _simhash_cache_lock:
        cached = _simhash_cache.get(cache_key)
        if cached is not None:
            return cached
    normalized = normalize_l2_batch(value)
    binary = normalized @ _projection(normalized.shape[1], bits, seed).T >= 0
    result = np.ascontiguousarray(np.packbits(binary, axis=1, bitorder="little"))
    with _simhash_cache_lock:
        if cache_key not in _simhash_cache and len(_simhash_cache) < _SIMHASH_CACHE_MAX:
            _simhash_cache[cache_key] = result
    return result


def cosine_scores(queries: np.ndarray, references: np.ndarray) -> np.ndarray:
    return normalize_l2_batch(queries) @ normalize_l2_batch(references).T


def metric_scores(
    queries: np.ndarray,
    references: np.ndarray,
    metric: str,
    config: SearchConfig,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    components: dict[str, np.ndarray] = {}
    if metric == "hamming":
        query_codes = simhash_codes(queries, config.simhash_bits, config.simhash_seed)
        reference_codes = simhash_codes(references, config.simhash_bits, config.simhash_seed)
        xor = np.bitwise_xor(query_codes[:, None, :], reference_codes[None, :, :])
        distances = np.unpackbits(xor, axis=2, bitorder="little").sum(axis=2)
        hamming = 1.0 - distances.astype(np.float32) / float(config.simhash_bits)
        components["hamming"] = hamming
        return hamming, components

    cosine = np.clip(cosine_scores(queries, references), -1.0, 1.0)
    components["cosine"] = cosine
    if metric == "cosine":
        return cosine, components

    if metric == "l2":
        l2_distance = np.sqrt(np.maximum(0.0, 2.0 - 2.0 * cosine))
        if config.l2_transform == "exponential":
            l2_similarity = np.exp(-l2_distance)
        elif config.l2_transform == "squared":
            l2_similarity = 1.0 - (l2_distance / 2.0) ** 2
        else:
            l2_similarity = 1.0 - l2_distance / 2.0
        components.update({"l2_distance": l2_distance, "l2": l2_similarity})
        return l2_similarity, components

    query_codes = simhash_codes(queries, config.simhash_bits, config.simhash_seed)
    reference_codes = simhash_codes(references, config.simhash_bits, config.simhash_seed)
    xor = np.bitwise_xor(query_codes[:, None, :], reference_codes[None, :, :])
    distances = np.unpackbits(xor, axis=2, bitorder="little").sum(axis=2)
    hamming = 1.0 - distances.astype(np.float32) / float(config.simhash_bits)
    components["hamming"] = hamming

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
        top_ref_weights = np.take_along_axis(reference_weights[None, :], top_indices, axis=1)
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
    duration_saturation_seconds: float | None = None,
    sub_centers: Sequence[np.ndarray] | None = None,
) -> SpeakerScore:
    if not references:
        raise ValueError("Speaker scoring requires at least one active reference")
    saturation = (
        float(duration_saturation_seconds)
        if duration_saturation_seconds is not None
        else config.duration_saturation_seconds
    )
    reference_matrix = np.stack([item.embedding for item in references])
    _, matrices = metric_scores(query.windows, reference_matrix, metric, config)
    _, centroid_matrices = metric_scores(
        query.centroid.reshape(1, -1), profile_centroid.reshape(1, -1), metric, config
    )
    if sub_centers:
        sub_matrix = np.stack(
            [np.asarray(vector, dtype=np.float32).reshape(-1) for vector in sub_centers]
        )
        _, sub_matrices = metric_scores(query.centroid.reshape(1, -1), sub_matrix, metric, config)
        centroid_values = {name: float(np.max(sub_matrices[name])) for name in sub_matrices}
    else:
        centroid_values = {name: float(centroid_matrices[name][0, 0]) for name in centroid_matrices}
    vad_factor = np.clip(
        [
            (1.0 - config.vad_activity_weight)
            + config.vad_activity_weight * float(np.clip(ref.vad_activity_ratio, 0.0, 1.0))
            for ref in references
        ],
        0.0,
        1.0,
    )
    snr_factor = np.array(
        [
            1.0
            / (
                1.0
                + np.exp(
                    -float(np.clip(ref.snr_db, -60.0, config.snr_saturation_db))
                    / max(config.snr_saturation_db / 4.0, 1e-6)
                )
            )
            for ref in references
        ],
        dtype=np.float32,
    )
    snr_factor = (1.0 - config.snr_weight) + config.snr_weight * snr_factor
    ref_quality = np.array(
        [
            ref.quality_score
            * min(ref.speech_duration_seconds / max(saturation, 1e-6), 1.0)
            * (1.0 - ref.clipping_ratio)
            * vad_factor[index]
            * snr_factor[index]
            for index, ref in enumerate(references)
        ],
        dtype=np.float32,
    )
    ref_quality_sum = float(ref_quality.sum())
    if ref_quality_sum > 0:
        ref_quality = ref_quality / ref_quality_sum * len(ref_quality)
    aggregated = {
        name: _aggregate_matrix(matrix, query.weights, config.rerank_top_m, ref_quality)
        for name, matrix in matrices.items()
    }
    reference_evidence = aggregated[metric]
    centroid_evidence = centroid_values[metric]
    final = (
        config.reference_evidence_weight * reference_evidence
        + config.centroid_evidence_weight * centroid_evidence
    )
    calibration = config.score_calibration.for_metric(metric)
    final = calibrate_score(final, calibration)
    component_values: dict[str, float] = {}
    for name in matrices:
        component_values[name] = calibrate_score(
            config.reference_evidence_weight * aggregated[name]
            + config.centroid_evidence_weight * centroid_values[name],
            calibration,
        )
    return SpeakerScore(final, reference_evidence, centroid_evidence, component_values)


def calibrate_score(
    score: float, config: ScoreCalibrationConfig | SigmoidCalibrationProfile
) -> float:
    if not config.enabled:
        return score
    return 1.0 / (1.0 + exp(-(config.sigmoid_a * score + config.sigmoid_b)))


def hybrid_retrieval_score(
    cosine_mean: float | None,
    hamming_mean: float | None,
    cosine_weight: float,
    hamming_weight: float,
) -> float:
    """Combine per-reference cosine/Hamming means into the hybrid retrieval score.

    When only one of the two means is available (an ANN index missed the reference),
    the available metric is mapped to a comparable scale as a fallback. When neither
    is available the reference contributed no evidence at all, so the term is 0.0.
    """
    if cosine_mean is not None and hamming_mean is not None:
        return cosine_weight * ((float(cosine_mean) + 1.0) / 2.0) + hamming_weight * float(
            hamming_mean
        )
    if cosine_mean is not None:
        return (float(cosine_mean) + 1.0) / 2.0
    if hamming_mean is not None:
        return float(hamming_mean)
    return 0.0


def merge_candidate_terms(
    reference_term: float | None,
    centroid_term: float | None,
    reference_weight: float,
    centroid_weight: float,
) -> float | None:
    """Blend retrieval-level reference and centroid terms with evidence weights."""
    if reference_term is None and centroid_term is None:
        return None
    reference_part = reference_weight * reference_term if reference_term is not None else 0.0
    centroid_part = centroid_weight * centroid_term if centroid_term is not None else 0.0
    return reference_part + centroid_part


def query_from_vector(vector: np.ndarray) -> QueryEmbeddingSet:
    value = normalize_l2(vector)
    return QueryEmbeddingSet(value, value.reshape(1, -1), np.ones(1, dtype=np.float32))
