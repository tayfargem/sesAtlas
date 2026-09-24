import json

import pytest

from speaker_recognition.benchmark.runner import (
    equal_error_rate,
    latency_percentiles,
    verification_rates,
)
from speaker_recognition.calibration import (
    apply_calibration,
    calibration_fingerprint,
    calibration_scope,
)
from speaker_recognition.config.models import ApplicationConfig
from speaker_recognition.exceptions import SearchIndexMismatchError


def test_benchmark_metrics_cover_empty_and_populated_inputs():
    assert latency_percentiles([]) == {"p50Ms": 0.0, "p95Ms": 0.0, "p99Ms": 0.0}
    percentiles = latency_percentiles([10.0, 20.0, 30.0])
    assert percentiles["p50Ms"] == 20.0
    assert percentiles["p95Ms"] == pytest.approx(29.0)
    assert verification_rates([0.9, 0.4], [0.8, 0.1], 0.5) == (0.5, 0.5)
    assert verification_rates([], [], 0.5) == (0.0, 0.0)
    assert equal_error_rate([], []) == (0.0, 0.0)
    assert equal_error_rate([0.9, 0.7], [0.4, 0.2]) == (0.0, 0.7)


def test_calibration_missing_and_mismatched_artifact_policies(tmp_path):
    config = ApplicationConfig()
    config.paths.calibration = tmp_path / "missing.json"
    assert apply_calibration(config, "model") is False

    config.search.require_calibration = True
    with pytest.raises(SearchIndexMismatchError, match="missing"):
        apply_calibration(config, "model")

    config.paths.calibration.write_text('{"fingerprint":"wrong"}', encoding="utf-8")
    with pytest.raises(SearchIndexMismatchError, match="does not match"):
        apply_calibration(config, "model")

    config.search.require_calibration = False
    assert apply_calibration(config, "model") is False


def test_valid_calibration_updates_supported_metric_thresholds(tmp_path):
    config = ApplicationConfig()
    config.paths.calibration = tmp_path / "matching.json"
    fingerprint = calibration_fingerprint(config, "model")
    config.paths.calibration.write_text(
        json.dumps(
            {
                "fingerprint": fingerprint,
                "metrics": {
                    "hybrid": {"targetFarThreshold": 0.91},
                    "unsupported": {"targetFarThreshold": 0.1},
                },
            }
        ),
        encoding="utf-8",
    )

    assert apply_calibration(config, "model") is True
    assert config.identification.metric_profiles["hybrid"].similarity_threshold == 0.91
    assert config.verification.metric_profiles["hybrid"].similarity_threshold == 0.91
    assert calibration_scope(config, "model")["modelKey"] == "model"


def test_valid_calibration_applies_cosine_threshold_to_compatibility_fields(tmp_path):
    config = ApplicationConfig()
    config.search.metric = "cosine"
    config.paths.calibration = tmp_path / "matching.json"
    fingerprint = calibration_fingerprint(config, "model")
    config.paths.calibration.write_text(
        json.dumps(
            {
                "fingerprint": fingerprint,
                "metrics": {"cosine": {"targetFarThreshold": 0.63}},
            }
        ),
        encoding="utf-8",
    )

    assert apply_calibration(config, "model") is True
    # Cosine thresholds are consumed from the top-level compatibility fields.
    assert config.identification.similarity_threshold == 0.63
    assert config.verification.similarity_threshold == 0.63
    assert config.identification.profile_for("cosine").similarity_threshold == 0.63
    assert config.verification.threshold_for("cosine") == 0.63
