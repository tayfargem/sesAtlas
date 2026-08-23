import numpy as np


def normalize_l2(vector: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    value = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(value))
    if norm <= eps:
        raise ValueError("Cannot L2-normalize a zero vector")
    return np.ascontiguousarray(value / norm, dtype=np.float32)


def normalize_l2_batch(matrix: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    value = np.asarray(matrix, dtype=np.float32)
    if value.ndim != 2:
        raise ValueError("Expected a two-dimensional matrix")
    norms = np.linalg.norm(value, axis=1, keepdims=True)
    if np.any(norms <= eps):
        raise ValueError("Cannot L2-normalize a matrix containing a zero row")
    return np.ascontiguousarray(value / norms, dtype=np.float32)
