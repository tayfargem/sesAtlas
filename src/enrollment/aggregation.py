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
