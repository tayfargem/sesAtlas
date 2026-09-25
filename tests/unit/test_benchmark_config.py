import pytest

from speaker_recognition.application.benchmark_config import apply_benchmark_overrides
from speaker_recognition.config.models import ApplicationConfig


def test_benchmark_overrides_do_not_mutate_base_config():
    base = ApplicationConfig()
    base.identification.metric_profiles["cosine"].similarity_threshold = 0.7

    result = apply_benchmark_overrides(
        base,
        {"metric": "hamming", "similarityThreshold": 0.81, "margin": 0.12},
    )

    assert result.search.metric == "hamming"
    assert result.identification.metric_profiles["hamming"].similarity_threshold == 0.81
    assert result.identification.metric_profiles["hamming"].min_top1_top2_margin == 0.12
    assert base.search.metric == "hybrid"
    assert base.identification.metric_profiles["cosine"].similarity_threshold == 0.7
    assert result.benchmark.warmup_runs == 0


def test_benchmark_overrides_reject_invalid_values():
    with pytest.raises(ValueError):
        apply_benchmark_overrides(ApplicationConfig(), {"metric": "not-a-metric"})
    with pytest.raises(ValueError):
        apply_benchmark_overrides(ApplicationConfig(), {"margin": "not-a-number"})
