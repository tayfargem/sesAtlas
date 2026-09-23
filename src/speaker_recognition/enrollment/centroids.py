"""Embedding aggregation helpers for enrollment: centroids and sub-centers.

Both functions reduce a set of reference embeddings into a speaker
signature. ``aggregate_embeddings`` computes a single weighted centroid;
``generate_sub_centers`` partitions the references into several
duration-weighted centroids that preserve intra-speaker variability for the
sub-center enrollment mode.
"""

from collections.abc import Sequence

import numpy as np

from speaker_recognition.utils.normalization import normalize_l2, normalize_l2_batch


def aggregate_embeddings(
    embeddings: Sequence[np.ndarray], weights: Sequence[float] | None = None
) -> np.ndarray:
    if not embeddings:
        raise ValueError("At least one embedding is required")
    matrix = normalize_l2_batch(np.stack(embeddings))
    if weights is None:
        centroid = matrix.mean(axis=0)
    else:
        values = np.asarray(weights, dtype=np.float32)
        if values.shape != (matrix.shape[0],) or np.any(values <= 0):
            raise ValueError("Weights must be positive and match embeddings")
        centroid = np.average(matrix, axis=0, weights=values)
    return normalize_l2(centroid)


def _duration_weights(durations: Sequence[float], count: int) -> np.ndarray:
    values = np.asarray(durations, dtype=np.float32)
    if values.size != count:
        raise ValueError("durations must match the number of embeddings")
    values = np.maximum(values, 0.0)
    if float(values.sum()) <= 0:
        return np.ones(count, dtype=np.float32)
    return values


def generate_sub_centers(
    embeddings: Sequence[np.ndarray],
    durations: Sequence[float],
    *,
    max_sub_centers: int,
    split_threshold: float,
) -> list[np.ndarray]:
    """Partition reference embeddings into at most ``max_sub_centers`` sub-centers.

    Each sub-center is a duration-weighted L2-normalized centroid of one deterministic
    cluster. Clusters are produced by repeatedly bisecting the bucket with the largest
    diameter (farthest-pair seeds, nearest-neighbor assignment) while the two halves
    stay at least ``split_threshold`` apart in cosine distance. When the references do
    not separate cleanly, a single centroid is returned as the safe fallback.

    The result is purely a function of the input ordering, so identical inputs always
    produce identical sub-centers.
    """
    if not embeddings:
        return []
    matrix = normalize_l2_batch(np.stack(embeddings))
    weights = _duration_weights(durations, matrix.shape[0])
    if matrix.shape[0] < 2 or max_sub_centers < 2:
        return [normalize_l2(np.average(matrix, axis=0, weights=weights))]

    similarities = matrix @ matrix.T
    simplex = np.eye(matrix.shape[0], dtype=bool)
    similarities[simplex] = 2.0  # ignore self-similarity

    def diameter(indices: np.ndarray) -> float:
        if indices.size < 2:
            return 0.0
        return float(1.0 - similarities[np.ix_(indices, indices)].min())

    def farthest_pair(indices: np.ndarray) -> tuple[int, int]:
        block = similarities[np.ix_(indices, indices)]
        flat = int(np.argmin(block))
        return int(indices[flat // indices.size]), int(indices[flat % indices.size])

    buckets: list[np.ndarray] = [np.arange(matrix.shape[0], dtype=np.intp)]
    while len(buckets) < max_sub_centers:
        largest = max(range(len(buckets)), key=lambda i: diameter(buckets[i]))
        if diameter(buckets[largest]) < split_threshold or buckets[largest].size < 2:
            break
        first, second = farthest_pair(buckets[largest])
        left = [first]
        right = [second]
        for index in buckets[largest]:
            if index in (first, second):
                continue
            target = left if similarities[index, first] >= similarities[index, second] else right
            target.append(int(index))
        buckets[largest : largest + 1] = [
            np.asarray(left, dtype=np.intp),
            np.asarray(right, dtype=np.intp),
        ]
    return [
        normalize_l2(np.average(matrix[bucket], axis=0, weights=weights[bucket]))
        for bucket in buckets
        if bucket.size
    ]
