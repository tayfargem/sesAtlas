"""Application-layer benchmark configuration overrides."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from speaker_recognition.config.models import ApplicationConfig


def apply_benchmark_overrides(
    base: ApplicationConfig, options: dict[str, Any]
) -> ApplicationConfig:
    """Return a validated benchmark config without mutating the live config."""
    candidate = base.model_copy(deep=True)
    try:
        if "metric" in options:
            candidate.search.metric = options["metric"]
        if "similarityThreshold" in options:
            profile = candidate.identification.profile_for(candidate.search.metric)
            profile.similarity_threshold = float(options["similarityThreshold"])
            if candidate.search.metric == "cosine":
                candidate.identification.similarity_threshold = profile.similarity_threshold
            else:
                candidate.identification.metric_profiles[candidate.search.metric] = profile
        if "margin" in options:
            profile = candidate.identification.profile_for(candidate.search.metric)
            profile.min_top1_top2_margin = float(options["margin"])
            if candidate.search.metric == "cosine":
                candidate.identification.min_top1_top2_margin = profile.min_top1_top2_margin
            else:
                candidate.identification.metric_profiles[candidate.search.metric] = profile
        candidate.benchmark.warmup_runs = 0
        return ApplicationConfig.model_validate(candidate.model_dump())
    except (TypeError, ValueError, ValidationError) as exc:
        raise ValueError(str(exc)) from exc
