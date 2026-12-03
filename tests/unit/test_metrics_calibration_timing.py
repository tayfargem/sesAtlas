import json
from typing import Any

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


def _updated(config: ApplicationConfig, **sections: dict[str, Any]) -> ApplicationConfig:
    """Overlay section updates onto a frozen ``ApplicationConfig``, one level deep."""
    return config.model_copy(
        update={
            name: getattr(config, name).model_copy(update=update)
            for name, update in sections.items()
        }
    )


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
    config = _updated(ApplicationConfig(), paths={"calibration": tmp_path / "missing.json"})
    _, applied = apply_calibration(config, "model")
    assert applied is False

    strict = _updated(config, search={"require_calibration": True})
    with pytest.raises(SearchIndexMismatchError, match="missing"):
        apply_calibration(strict, "model")

    (tmp_path / "missing.json").write_text('{"fingerprint":"wrong"}', encoding="utf-8")
    with pytest.raises(SearchIndexMismatchError, match="does not match"):
        apply_calibration(strict, "model")

    _, applied = apply_calibration(config, "model")
    assert applied is False


def test_valid_calibration_updates_supported_metric_thresholds(tmp_path):
    config = _updated(ApplicationConfig(), paths={"calibration": tmp_path / "matching.json"})
    fingerprint = calibration_fingerprint(config, "model")
    (tmp_path / "matching.json").write_text(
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

    yaml_threshold = config.identification.metric_profiles["hybrid"].similarity_threshold
    calibrated, applied = apply_calibration(config, "model")
    assert applied is True
    assert calibrated.identification.metric_profiles["hybrid"].similarity_threshold == 0.91
    assert calibrated.verification.metric_profiles["hybrid"].similarity_threshold == 0.91
    # The submitted tree is untouched: calibration is adopted, never mutated in.
    assert config.identification.metric_profiles["hybrid"].similarity_threshold == yaml_threshold
    assert calibration_scope(config, "model")["modelKey"] == "model"


def test_valid_calibration_applies_cosine_threshold_to_compatibility_fields(tmp_path):
    config = _updated(
        ApplicationConfig(),
        paths={"calibration": tmp_path / "matching.json"},
        search={"metric": "cosine"},
    )
    fingerprint = calibration_fingerprint(config, "model")
    (tmp_path / "matching.json").write_text(
        json.dumps(
            {
                "fingerprint": fingerprint,
                "metrics": {"cosine": {"targetFarThreshold": 0.63}},
            }
        ),
        encoding="utf-8",
    )

    calibrated, applied = apply_calibration(config, "model")
    assert applied is True
    # Cosine thresholds are consumed from the top-level compatibility fields.
    assert calibrated.identification.similarity_threshold == 0.63
    assert calibrated.verification.similarity_threshold == 0.63
    assert calibrated.identification.profile_for("cosine").similarity_threshold == 0.63
    assert calibrated.verification.threshold_for("cosine") == 0.63


def test_malformed_calibration_artifact_fails_with_actionable_error(tmp_path):
    """m5 regression guard: a corrupt artifact is corruption, not staleness —
    it must raise a typed, actionable error instead of a raw JSONDecodeError
    or KeyError, regardless of require_calibration."""
    artifact = tmp_path / "matching.json"
    config = _updated(ApplicationConfig(), paths={"calibration": artifact})
    fingerprint = calibration_fingerprint(config, "model")

    artifact.write_text("{not json", encoding="utf-8")
    with pytest.raises(SearchIndexMismatchError, match="malformed"):
        apply_calibration(config, "model")

    artifact.write_text('["a", "list"]', encoding="utf-8")
    with pytest.raises(SearchIndexMismatchError, match="not a JSON object"):
        apply_calibration(config, "model")

    # A fresh fingerprint with a broken structure is still corruption.
    artifact.write_text(json.dumps({"fingerprint": fingerprint}), encoding="utf-8")
    with pytest.raises(SearchIndexMismatchError, match="'metrics' object"):
        apply_calibration(config, "model")

    artifact.write_text(
        json.dumps({"fingerprint": fingerprint, "metrics": {"hybrid": {}}}),
        encoding="utf-8",
    )
    with pytest.raises(SearchIndexMismatchError, match="targetFarThreshold"):
        apply_calibration(config, "model")


def test_calibration_threshold_override_is_logged(tmp_path, caplog):
    """m5 regression guard: the artifact overrides the YAML thresholds, so the
    override must be visible in the log."""
    import logging

    artifact = tmp_path / "matching.json"
    config = _updated(ApplicationConfig(), paths={"calibration": artifact})
    fingerprint = calibration_fingerprint(config, "model")
    artifact.write_text(
        json.dumps(
            {"fingerprint": fingerprint, "metrics": {"hybrid": {"targetFarThreshold": 0.91}}}
        ),
        encoding="utf-8",
    )

    with caplog.at_level(logging.INFO, logger="sa_speaker.calibration"):
        _, applied = apply_calibration(config, "model")
        assert applied is True

    overrides = [record for record in caplog.records if "calibration_override" in record.message]
    assert len(overrides) == 1
    assert "metric=hybrid" in overrides[0].getMessage()
    assert "calibrated_threshold=0.9100" in overrides[0].getMessage()


def test_calibration_scope_tracks_score_scale_settings():
    """Score-scale settings must reach the fingerprint: an artifact
    calibrated under one duration_saturation regime must not
    survive a change of the other."""
    config = ApplicationConfig()
    baseline = calibration_fingerprint(config, "model")
    assert (
        calibration_scope(config, "model")["durationSaturationSeconds"]
        == config.search.duration_saturation_seconds
    )

    changed = _updated(config, search={"duration_saturation_seconds": 42.0})
    assert calibration_fingerprint(changed, "model") != baseline


def test_calibration_scope_tracks_l2_transform():
    """The L2 transform maps the `l2` scores the multi-metric analysis comparison
    decides on, so an artifact calibrated under one transform must not survive a
    change of it: the setting reaches the calibration fingerprint."""
    config = ApplicationConfig()
    baseline = calibration_fingerprint(config, "model")
    assert calibration_scope(config, "model")["l2Transform"] == config.search.l2_transform

    changed = _updated(config, search={"l2_transform": "exponential"})
    assert calibration_fingerprint(changed, "model") != baseline


def test_engine_checks_calibration_after_saturation_normalization(tmp_path):
    """The engine derives search.duration_saturation_seconds from the
    enrollment knob; the fingerprint check must see that effective value, not
    the raw YAML one. The calibrated limits land on the engine's own tree —
    the submitted config is never written to behind its back."""
    config = _updated(
        ApplicationConfig(),
        embedding={"provider": "fake"},
        search={"backend": "numpy", "duration_saturation_seconds": 10.0},
        enrollment={"duration_saturation_seconds": 33.0},
        paths={
            "database": tmp_path / "speaker.db",
            "calibration": tmp_path / "matching.json",
        },
    )
    # Fingerprint computed on the effective (enrollment-derived) value, while
    # `config` keeps the raw search value; the engine must normalize before
    # checking.
    effective = _updated(config, search={"duration_saturation_seconds": 33.0})
    fingerprint = calibration_fingerprint(effective, "fake_deterministic")
    (tmp_path / "matching.json").write_text(
        json.dumps(
            {"fingerprint": fingerprint, "metrics": {"hybrid": {"targetFarThreshold": 0.77}}}
        ),
        encoding="utf-8",
    )
    yaml_threshold = config.identification.metric_profiles["hybrid"].similarity_threshold

    engine = create_speaker_engine(config)
    try:
        assert engine.config.identification.metric_profiles["hybrid"].similarity_threshold == 0.77
        assert (
            config.identification.metric_profiles["hybrid"].similarity_threshold == yaml_threshold
        )
    finally:
        engine.close()


def test_calibrate_score_overflow_and_underflow():
    from sa_speaker.config import SigmoidCalibrationProfile
    from sa_speaker.matching import calibrate_score

    profile = SigmoidCalibrationProfile(enabled=True, sigmoid_a=100.0, sigmoid_b=0.0)
    # Extremely negative score -> z = -(100 * -20) = 2000 -> would overflow math.exp
    assert calibrate_score(-20.0, profile) == 0.0
    # Extremely positive score -> z = -(100 * 20) = -2000 -> exp(-2000) underflow
    assert calibrate_score(20.0, profile) == 1.0
