import numpy as np

from sa_speaker.cohort import apply_snorm, compute_cohort_stats


def test_compute_cohort_stats_empty():
    mean, std = compute_cohort_stats(np.array([]))
    assert mean == 0.0
    assert std == 1.0


def test_compute_cohort_stats_top_k():
    scores = np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.8, 0.9])
    mean, std = compute_cohort_stats(scores, top_k=2)
    # Top 2 are 0.8 and 0.9
    assert np.isclose(mean, 0.85)
    assert np.isclose(std, 0.05)


def test_apply_snorm_symmetry_and_scaling():
    q_cohort = np.array([0.4, 0.5, 0.6])
    t_cohort = np.array([0.3, 0.5, 0.7])
    raw_score = 0.8
    snorm_score = apply_snorm(raw_score, q_cohort, t_cohort, top_k=3)
    assert isinstance(snorm_score, float)
    # Both mu_q=0.5, mu_t=0.5, raw_score > 0.5, so snorm should be positive
    assert snorm_score > 0.0
