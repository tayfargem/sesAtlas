"""Application-layer benchmark configuration overrides."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from sa_app.config.assembly import ApplicationConfig
from sa_speaker.config import IdentificationConfig


def override_metric_profile(
    identification: IdentificationConfig,
    metric: str,
    update: dict[str, float],
) -> IdentificationConfig:
    """Derive an identification config with one metric profile's fields overridden.

    Cosine consumes the top-level compatibility fields — ``profile_for``
    reads them, never the profile entry — so a cosine override lands there;
    every other metric updates its ``metric_profiles`` entry. The trees are
    frozen, so the override is a derivation, never a write into the tree the
    caller holds.
    """
    if metric == "cosine":
        return identification.model_copy(update=update)
    profiles = dict(identification.metric_profiles)
    profiles[metric] = profiles[metric].model_copy(update=update)
    return identification.model_copy(update={"metric_profiles": profiles})


def apply_benchmark_overrides(
    base: ApplicationConfig, options: dict[str, Any]
) -> ApplicationConfig:
    """Return a validated benchmark config without mutating the live config."""
    candidate = base
    try:
        if "metric" in options:
            candidate = candidate.model_copy(
                update={"search": candidate.search.model_copy(update={"metric": options["metric"]})}
            )
        if "similarityThreshold" in options:
            candidate = candidate.model_copy(
                update={
                    "identification": override_metric_profile(
                        candidate.identification,
                        candidate.search.metric,
                        {"similarity_threshold": float(options["similarityThreshold"])},
                    )
                }
            )
        if "margin" in options:
            candidate = candidate.model_copy(
                update={
                    "identification": override_metric_profile(
                        candidate.identification,
                        candidate.search.metric,
                        {"min_top1_top2_margin": float(options["margin"])},
                    )
                }
            )
        candidate = candidate.model_copy(
            update={"benchmark": candidate.benchmark.model_copy(update={"warmup_runs": 0})}
        )
        return ApplicationConfig.model_validate(candidate.model_dump())
    except (TypeError, ValueError, ValidationError, KeyError) as exc:
        raise ValueError(str(exc)) from exc
