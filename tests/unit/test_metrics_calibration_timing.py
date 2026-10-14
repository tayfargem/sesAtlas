import json

import pytest

from sa_app.benchmark.runner import (
    equal_error_rate,
    latency_percentiles,
    verification_rates,
)
from sa_app.config.assembly import ApplicationConfig
from sa_core.exceptions import SearchIndexMismatchError
from sa_speaker.calibration import (
    apply_calibration,
    calibration_fingerprint,
    calibration_scope,
)
from sa_speaker.speaker_engine import create_speaker_engine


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


def test_malformed_calibration_artifact_fails_with_actionable_error(tmp_path):
    """m5 regression guard: a corrupt artifact is corruption, not staleness —
    it must raise a typed, actionable error instead of a raw JSONDecodeError
    or KeyError, regardless of require_calibration."""
    config = ApplicationConfig()
    config.paths.calibration = tmp_path / "matching.json"
    fingerprint = calibration_fingerprint(config, "model")

    config.paths.calibration.write_text("{not json", encoding="utf-8")
    with pytest.raises(SearchIndexMismatchError, match="malformed"):
        apply_calibration(config, "model")

    config.paths.calibration.write_text('["a", "list"]', encoding="utf-8")
    with pytest.raises(SearchIndexMismatchError, match="not a JSON object"):
        apply_calibration(config, "model")

    # A fresh fingerprint with a broken structure is still corruption.
    config.paths.calibration.write_text(json.dumps({"fingerprint": fingerprint}), encoding="utf-8")
    with pytest.raises(SearchIndexMismatchError, match="'metrics' object"):
        apply_calibration(config, "model")

    config.paths.calibration.write_text(
        json.dumps({"fingerprint": fingerprint, "metrics": {"hybrid": {}}}),
        encoding="utf-8",
    )
    with pytest.raises(SearchIndexMismatchError, match="targetFarThreshold"):
        apply_calibration(config, "model")


def test_calibration_threshold_override_is_logged(tmp_path, caplog):
    """m5 regression guard: the artifact overrides the YAML thresholds in
    place, so the override must be visible in the log."""
    import logging

    config = ApplicationConfig()
    config.paths.calibration = tmp_path / "matching.json"
    fingerprint = calibration_fingerprint(config, "model")
    config.paths.calibration.write_text(
        json.dumps(
            {"fingerprint": fingerprint, "metrics": {"hybrid": {"targetFarThreshold": 0.91}}}
        ),
        encoding="utf-8",
    )

    with caplog.at_level(logging.INFO, logger="sa_speaker.calibration"):
        assert apply_calibration(config, "model") is True

    overrides = [record for record in caplog.records if "calibration_override" in record.message]
    assert len(overrides) == 1
    assert "metric=hybrid" in overrides[0].getMessage()
    assert "calibrated_threshold=0.9100" in overrides[0].getMessage()


def test_calibration_scope_tracks_score_scale_settings():
    """Both score-scale settings must reach the fingerprint: an artifact
    calibrated under one l2_transform or duration_saturation regime must not
    survive a change of the other."""
    config = ApplicationConfig()
    baseline = calibration_fingerprint(config, "model")
    assert calibration_scope(config, "model")["l2Transform"] == config.search.l2_transform
    assert (
        calibration_scope(config, "model")["durationSaturationSeconds"]
        == config.search.duration_saturation_seconds
    )

    config.search.l2_transform = "squared"
    config.search.duration_saturation_seconds = 42.0
    assert calibration_fingerprint(config, "model") != baseline


def test_engine_checks_calibration_after_saturation_normalization(tmp_path):
    """The engine derives search.duration_saturation_seconds from the
    enrollment knob; the fingerprint check must see that effective value, not
    the raw YAML one."""
    config = ApplicationConfig()
    config.embedding.provider = "fake"
    config.search.backend = "numpy"
    config.paths.database = tmp_path / "speaker.db"
    config.paths.calibration = tmp_path / "matching.json"
    config.enrollment.duration_saturation_seconds = 33.0
    # Fingerprint computed on the effective (enrollment-derived) value.
    config.search.duration_saturation_seconds = 33.0
    fingerprint = calibration_fingerprint(config, "fake_deterministic")
    config.paths.calibration.write_text(
        json.dumps(
            {"fingerprint": fingerprint, "metrics": {"hybrid": {"targetFarThreshold": 0.77}}}
        ),
        encoding="utf-8",
    )
    # Reset to the raw search value; the engine must normalize before checking.
    config.search.duration_saturation_seconds = 10.0

    engine = create_speaker_engine(config)
    try:
        assert config.identification.metric_profiles["hybrid"].similarity_threshold == 0.77
    finally:
        engine.close()
