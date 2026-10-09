"""Cohort-based score normalization (S-norm).

Normalizes speaker verification and identification match scores using an uncalibrated
background cohort to reduce inter-session acoustic variance and channel mismatch.
"""

from __future__ import annotations

import numpy as np


def compute_cohort_stats(
    scores: np.ndarray,
    *,
    top_k: int = 50,
) -> tuple[float, float]:
    """Compute mean and standard deviation of top-K cohort scores.

    Parameters
    ----------
    scores:
        1D array of similarity scores against cohort references.
    top_k:
        Number of highest cohort scores to include in statistics calculation.
    """
    flat = np.asarray(scores, dtype=np.float32).ravel()
    if flat.size == 0:
        return 0.0, 1.0
    k = min(top_k, flat.size)
    partitioned = np.partition(flat, -k)[-k:] if k < flat.size else flat
    mean = float(np.mean(partitioned))
    std = float(np.std(partitioned))
    if std < 1e-6:
        std = 1.0
    return mean, std


def apply_snorm(
    raw_score: float,
    query_cohort_scores: np.ndarray,
    target_cohort_scores: np.ndarray,
    *,
    top_k: int = 50,
) -> float:
    """Compute Symmetric Score Normalization (S-norm) for a query-target pair.

    S-norm averages Z-norm (query against cohort) and T-norm (target against cohort):
        score_snorm = 0.5 * ((score - mu_q) / sigma_q + (score - mu_t) / sigma_t)
    """
    mu_q, sigma_q = compute_cohort_stats(query_cohort_scores, top_k=top_k)
    mu_t, sigma_t = compute_cohort_stats(target_cohort_scores, top_k=top_k)
    z_norm = (raw_score - mu_q) / sigma_q
    t_norm = (raw_score - mu_t) / sigma_t
    return float(0.5 * (z_norm + t_norm))
