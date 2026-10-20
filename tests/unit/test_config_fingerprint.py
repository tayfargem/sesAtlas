"""Deterministic tests for embedding extraction-config provenance."""

import json
from hashlib import sha256

from config_factory import updated

from sa_app.config.assembly import ApplicationConfig
from sa_speaker.config import (
    compare_configs,
    compute_fingerprint,
    extract_extraction_config,
)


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


def test_extract_extraction_config_includes_active_audio_series():
    config = ApplicationConfig()
    config = updated(
        config,
        audio={
            "analysis_window_origin": "tail",
            "analysis_window_seconds": 120.0,
            "mono_merge": "energy_select",
            "merge_window_seconds": 0.5,
        },
    )

    extracted = extract_extraction_config(config)

    assert extracted["analysis_window_origin"] == "tail"
    assert extracted["analysis_window_seconds"] == 120.0
    assert extracted["mono_merge"] == "energy_select"
    assert extracted["merge_window_seconds"] == 0.5


def test_extract_extraction_config_omits_storage_only_skip_rules():
    config = ApplicationConfig()
    config = updated(
        config,
        audio={
            "min_file_duration_seconds": 60.0,
            "min_file_size_bytes": 3145728,
            "mono_merge": "mean",
            "analysis_window_origin": "full",
        },
    )

    extracted = extract_extraction_config(config)

    assert "min_file_duration_seconds" not in extracted
    assert "min_file_size_bytes" not in extracted
    assert "mono_merge" not in extracted
    assert "analysis_window_origin" not in extracted


def test_extract_extraction_config_reflects_hard_filtering_tail_window():
    config = ApplicationConfig()
    config = updated(config, enrollment={"hard_filtering": True, "hard_filter_tail_seconds": 90.0})

    extracted = extract_extraction_config(config)

    assert extracted["analysis_window_origin"] == "tail"
    assert extracted["analysis_window_seconds"] == 90.0


def test_extract_extraction_config_hard_filtering_wins_over_audio_window():
    config = ApplicationConfig()
    config = updated(
        config,
        audio={"analysis_window_origin": "head", "analysis_window_seconds": 30.0},
        enrollment={"hard_filtering": True},
    )

    extracted = extract_extraction_config(config)

    assert extracted["analysis_window_origin"] == "tail"
    assert extracted["analysis_window_seconds"] == 60.0


def test_fingerprint_is_stable_and_order_independent():
    base = {"a": 1, "b": [2, 3], "c": "x"}
    reordered = {"c": "x", "b": [2, 3], "a": 1}

    assert compute_fingerprint(base) == compute_fingerprint(reordered)
    assert compute_fingerprint(base) != compute_fingerprint({**base, "a": 2})


def test_fingerprint_is_content_hash_across_processes():
    base = {"a": 1, "b": [2, 3], "c": "x"}
    serialized = json.dumps(base, sort_keys=True, ensure_ascii=False)
    expected = sha256(serialized.encode("utf-8")).hexdigest()[:16]

    # Pins the algorithm: the value must equal the SHA-256 of the serialized
    # config, never Python's per-process salted built-in hash().
    assert compute_fingerprint(base) == expected


def test_compare_configs_reports_mismatched_parameter_names():
    current = {"window_seconds": 3.0, "vad_threshold": 0.5}

    match, mismatched = compare_configs(current, current)
    assert match
    assert mismatched == []

    match, mismatched = compare_configs({"window_seconds": 5.0, "vad_threshold": 0.7}, current)
    assert not match
    assert set(mismatched) == {"window_seconds", "vad_threshold"}

    match, mismatched = compare_configs({"window_seconds": 3.0}, current)
    assert not match
    assert mismatched == ["vad_threshold"]


def test_compare_configs_treats_missing_stored_config_as_compatible():
    match, mismatched = compare_configs(None, {"window_seconds": 3.0})
    assert match
    assert mismatched == []
