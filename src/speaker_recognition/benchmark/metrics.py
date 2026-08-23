import numpy as np


def latency_percentiles(values_ms: list[float]) -> dict[str, float]:
    if not values_ms:
        return {"p50Ms": 0.0, "p95Ms": 0.0, "p99Ms": 0.0}
    return {
        "p50Ms": float(np.percentile(values_ms, 50)),
        "p95Ms": float(np.percentile(values_ms, 95)),
        "p99Ms": float(np.percentile(values_ms, 99)),
    }


def verification_rates(
    same_scores: list[float], different_scores: list[float], threshold: float
) -> tuple[float, float]:
    far = float(np.mean(np.asarray(different_scores) >= threshold)) if different_scores else 0.0
    frr = float(np.mean(np.asarray(same_scores) < threshold)) if same_scores else 0.0
    return far, frr


def equal_error_rate(
    same_scores: list[float], different_scores: list[float]
) -> tuple[float, float]:
    values = sorted(set(same_scores + different_scores))
    if not values:
        return 0.0, 0.0
    best = (float("inf"), 0.0, 0.0)
    for threshold in values:
        far, frr = verification_rates(same_scores, different_scores, threshold)
        candidate = (abs(far - frr), threshold, (far + frr) / 2)
        if candidate < best:
            best = candidate
    return float(best[2]), float(best[1])
