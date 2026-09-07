"""Deterministic tests for embedding extraction-config provenance."""

from speaker_recognition.config.fingerprint import (
    compare_configs,
    compute_fingerprint,
    extract_extraction_config,
)
from speaker_recognition.config.models import ApplicationConfig


def test_extract_extraction_config_covers_critical_parameters():
    config = ApplicationConfig()
    extracted = extract_extraction_config(config)

    assert extracted == {
        "window_seconds": 3.0,
        "window_hop_seconds": 1.5,
        "max_query_windows": 6,
        "min_segment_seconds": 1.0,
        "target_sample_rate": 16000,
        "channel_mode": "auto",
        "vad_threshold": 0.5,
        "vad_min_speech_duration_ms": 250,
        "vad_min_silence_duration_ms": 100,
    }


def test_fingerprint_is_stable_and_order_independent():
    base = {"a": 1, "b": [2, 3], "c": "x"}
    reordered = {"c": "x", "b": [2, 3], "a": 1}

    assert compute_fingerprint(base) == compute_fingerprint(reordered)
    assert compute_fingerprint(base) != compute_fingerprint({**base, "a": 2})


def test_compare_configs_reports_mismatched_parameter_names():
    current = {"window_seconds": 3.0, "vad_threshold": 0.5}

    match, mismatched = compare_configs(current, current)
    assert match
    assert mismatched == []

    match, mismatched = compare_configs(
        {"window_seconds": 5.0, "vad_threshold": 0.7}, current
    )
    assert not match
    assert set(mismatched) == {"window_seconds", "vad_threshold"}

    match, mismatched = compare_configs({"window_seconds": 3.0}, current)
    assert not match
    assert mismatched == ["vad_threshold"]


def test_compare_configs_treats_missing_stored_config_as_compatible():
    match, mismatched = compare_configs(None, {"window_seconds": 3.0})
    assert match
    assert mismatched == []
