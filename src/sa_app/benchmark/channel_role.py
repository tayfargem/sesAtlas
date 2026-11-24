"""Evaluation metrics for IVR-based stereo channel role detection.

Computes correct, wrong, and undetermined rates alongside analytical coin-flip
baselines (both full-coverage 50/50 guessing and matched-coverage 50/50 guessing
on the subset of calls where the module made a decision), plus Wilson 95%
confidence intervals and an exact one-sided binomial test against chance.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from math import sqrt
from typing import Any

from scipy.stats import binomtest

_Z_95 = 1.959963984540054


@dataclass(slots=True, frozen=True)
class ChannelRoleTrial:
    """One labelled stereo call outcome for channel-role evaluation."""

    expected_channel: int | None
    predicted_channel: int | None
    reason: str = ""
    unusable: bool = False


def wilson_interval(
    successes: int,
    total: int,
    z: float = _Z_95,
) -> tuple[float, float] | None:
    """Return the two-sided Wilson score confidence interval, or ``None`` if ``total == 0``."""
    if total <= 0:
        return None
    p_hat = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p_hat + z2 / (2.0 * total)) / denom
    half = (z * sqrt((p_hat * (1.0 - p_hat) + z2 / (4.0 * total)) / total)) / denom
    return max(0.0, center - half), min(1.0, center + half)


def exact_binomial_p_value_vs_chance(
    successes: int,
    total: int,
    chance: float = 0.5,
) -> float | None:
    """Return one-sided exact binomial p-value for beating ``chance``, or ``None`` if empty."""
    if total <= 0:
        return None
    return float(binomtest(successes, total, p=chance, alternative="greater").pvalue)


def evaluate_channel_role(trials: Sequence[ChannelRoleTrial]) -> dict[str, Any]:
    """Compute correct/wrong/undetermined metrics and analytical coin-flip baselines."""
    total_calls = len(trials)
    unusable_calls = sum(1 for item in trials if item.unusable or item.expected_channel is None)
    evaluated = [item for item in trials if not item.unusable and item.expected_channel is not None]
    evaluated_calls = len(evaluated)

    correct_count = 0
    wrong_count = 0
    undetermined_count = 0
    reason_counts: Counter[str] = Counter()

    for item in evaluated:
        if item.predicted_channel is None:
            undetermined_count += 1
            reason_counts[item.reason or "UNDETERMINED"] += 1
        elif item.predicted_channel == item.expected_channel:
            correct_count += 1
        else:
            wrong_count += 1

    decided_count = correct_count + wrong_count
    if evaluated_calls > 0:
        correct_rate = correct_count / evaluated_calls
        wrong_rate = wrong_count / evaluated_calls
        undetermined_rate = undetermined_count / evaluated_calls
        coverage = decided_count / evaluated_calls
    else:
        correct_rate = 0.0
        wrong_rate = 0.0
        undetermined_rate = 0.0
        coverage = 0.0

    selective_accuracy = (correct_count / decided_count) if decided_count > 0 else None
    selective_ci = wilson_interval(correct_count, decided_count)
    wrong_ci = wilson_interval(wrong_count, evaluated_calls)
    p_value = exact_binomial_p_value_vs_chance(correct_count, decided_count, chance=0.5)

    return {
        "total_calls": total_calls,
        "evaluated_calls": evaluated_calls,
        "unusable_calls": unusable_calls,
        "correct_count": correct_count,
        "wrong_count": wrong_count,
        "undetermined_count": undetermined_count,
        "decided_count": decided_count,
        "correct_rate": round(correct_rate, 6),
        "wrong_rate": round(wrong_rate, 6),
        "undetermined_rate": round(undetermined_rate, 6),
        "coverage": round(coverage, 6),
        "selective_accuracy": round(selective_accuracy, 6)
        if selective_accuracy is not None
        else None,
        "selective_accuracy_ci95": (
            [round(selective_ci[0], 6), round(selective_ci[1], 6)]
            if selective_ci is not None
            else None
        ),
        "wrong_rate_upper_ci95": round(wrong_ci[1], 6) if wrong_ci is not None else None,
        "binomial_p_value_vs_coin_flip": p_value,
        "coin_flip_full": {
            "correct_rate": 0.5,
            "wrong_rate": 0.5,
            "undetermined_rate": 0.0,
            "selective_accuracy": 0.5,
        },
        "coin_flip_matched_coverage": {
            "correct_rate": round(coverage / 2.0, 6),
            "wrong_rate": round(coverage / 2.0, 6),
            "undetermined_rate": round(undetermined_rate, 6),
            "selective_accuracy": 0.5 if decided_count > 0 else None,
        },
        "undetermined_reasons": dict(sorted(reason_counts.items())),
    }


def render_channel_role_markdown(report: dict[str, Any]) -> str:
    """Format a channel-role evaluation report as a Markdown comparison table."""

    def _pct(value: float | None) -> str:
        return "n/a" if value is None else f"{value * 100.0:.2f}%"

    full = report["coin_flip_full"]
    matched = report["coin_flip_matched_coverage"]

    def _row(label: str, data: dict[str, Any]) -> str:
        return (
            f"| {label} | {_pct(data['correct_rate'])} | {_pct(data['wrong_rate'])} "
            f"| {_pct(data['undetermined_rate'])} | {_pct(data['selective_accuracy'])} |"
        )

    lines = [
        "| Method | Correct | Wrong | Undetermined | Selective accuracy |",
        "| --- | ---: | ---: | ---: | ---: |",
        _row("Module", report),
        _row("Coin flip (full coverage)", full),
        _row("Coin flip (matched coverage)", matched),
    ]
    return "\n".join(lines)


def sweep_channel_role_thresholds(
    scored_calls: Sequence[tuple[int | None, tuple[float | None, float | None], bool]],
    *,
    min_scores: Sequence[float] = (0.45, 0.50, 0.55, 0.60, 0.65, 0.70),
    min_margins: Sequence[float] = (0.05, 0.10, 0.15, 0.20),
) -> list[dict[str, Any]]:
    """Evaluate a grid of ``(min_score, min_margin)`` pairs on pre-scored stereo calls.

    Each item in ``scored_calls`` is ``(expected_channel, (score_left, score_right), unusable)``.
    Useful on a ``calib`` split to inspect the risk-coverage tradeoff without re-embedding.
    """
    grid: list[dict[str, Any]] = []
    for min_score in min_scores:
        for min_margin in min_margins:
            trials: list[ChannelRoleTrial] = []
            for expected, scores, unusable in scored_calls:
                if unusable or expected is None:
                    trials.append(ChannelRoleTrial(None, None, reason="UNUSABLE", unusable=True))
                    continue
                s0, s1 = scores
                if s0 is None and s1 is None:
                    trials.append(ChannelRoleTrial(expected, None, reason="NO_SPEECH_IN_HEAD"))
                    continue
                v0 = s0 if s0 is not None else float("-inf")
                v1 = s1 if s1 is not None else float("-inf")
                best_ch = 0 if v0 >= v1 else 1
                best_score = scores[best_ch]
                assert best_score is not None
                other = scores[1 - best_ch]
                effective_other = max(0.0, other) if other is not None else 0.0
                margin = best_score - effective_other
                if best_score < min_score:
                    trials.append(ChannelRoleTrial(expected, None, reason="LOW_CONFIDENCE"))
                elif margin < min_margin:
                    trials.append(ChannelRoleTrial(expected, None, reason="AMBIGUOUS"))
                else:
                    trials.append(ChannelRoleTrial(expected, best_ch, reason="MATCHED"))
            summary = evaluate_channel_role(trials)
            grid.append(
                {
                    "min_score": min_score,
                    "min_margin": min_margin,
                    "correct_rate": summary["correct_rate"],
                    "wrong_rate": summary["wrong_rate"],
                    "undetermined_rate": summary["undetermined_rate"],
                    "coverage": summary["coverage"],
                    "selective_accuracy": summary["selective_accuracy"],
                }
            )
    return grid
