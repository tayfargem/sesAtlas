"""Unit tests for the per-source record-filter quick set."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from sa_app.record_filters import (
    RecordFilters,
    filters_from_record,
    run_enrollment_overrides,
)
from sa_core.config.models import AudioConfig


def test_apply_to_without_any_knob_returns_the_same_audio():
    audio = AudioConfig()

    assert RecordFilters().apply_to(audio) is audio


def test_apply_to_overlays_only_the_set_knobs():
    audio = AudioConfig()

    filtered = RecordFilters(
        minDurationSeconds=3.5,
        minSizeBytes=2048,
        maxDurationSeconds=40.0,
        overDurationPolicy="truncate",
        cropOrigin="tail",
        cropSeconds=12.0,
    ).apply_to(audio)

    assert filtered is not audio
    assert filtered.min_file_duration_seconds == 3.5
    assert filtered.min_file_size_bytes == 2048
    assert filtered.max_duration_seconds == 40.0
    assert filtered.over_duration_policy == "truncate"
    assert filtered.analysis_window_origin == "tail"
    assert filtered.analysis_window_seconds == 12.0
    # Untouched knobs keep the base values.
    assert filtered.target_sample_rate == audio.target_sample_rate


def test_from_audio_config_round_trips_through_apply_to():
    audio = AudioConfig()

    seeded = RecordFilters.from_audio_config(audio)

    assert seeded.apply_to(audio) == audio


def test_apply_to_rejects_invalid_values():
    with pytest.raises(ValidationError):
        RecordFilters(minDurationSeconds=-1)
    with pytest.raises(ValidationError):
        RecordFilters(maxDurationSeconds=0)
    with pytest.raises(ValidationError):
        RecordFilters(cropOrigin="sideways")


def test_filters_from_record_ignores_missing_and_invalid_blobs():
    assert filters_from_record(None) is None
    assert filters_from_record({}) is None
    assert filters_from_record({"id": "x"}) is None
    assert filters_from_record({"id": "x", "recordFilters": None}) is None
    assert filters_from_record({"id": "x", "recordFilters": {"minDurationSeconds": -4}}) is None


def test_filters_from_record_parses_a_saved_set():
    source = {"id": "x", "recordFilters": {"minDurationSeconds": 2.0, "cropOrigin": "head"}}

    parsed = filters_from_record(source)

    assert parsed is not None
    assert parsed.minDurationSeconds == 2.0
    assert parsed.cropOrigin == "head"


def test_run_enrollment_overrides_is_none_without_saved_filters(demo_config):
    assert run_enrollment_overrides(demo_config, None) is None
    assert run_enrollment_overrides(demo_config, {"id": "x"}) is None


def test_run_enrollment_overrides_folds_filters_into_settings_audio(demo_config):
    source = {"id": "x", "recordFilters": {"minDurationSeconds": 8.0, "cropOrigin": "head"}}

    overrides = run_enrollment_overrides(demo_config, source)

    assert overrides is not None
    settings, base_audio = overrides
    assert base_audio.min_file_duration_seconds == 8.0
    assert base_audio.analysis_window_origin == "head"
    assert settings.audio == base_audio
    # The global configuration is untouched.
    assert demo_config.audio.min_file_duration_seconds == 0.0
