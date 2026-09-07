from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from speaker_recognition.config.loader import load_config
from speaker_recognition.config.models import (
    ApplicationConfig,
    DiarizationConfig,
    EmbeddingConfig,
    EnrollmentConfig,
    VadConfig,
)
from speaker_recognition.diarization.factory import (
    FakeAlternatingDiarizer,
    SingleSpeakerDiarizer,
    create_diarizer,
)
from speaker_recognition.embedding.factory import create_embedder
from speaker_recognition.embedding.fake import DeterministicFakeEmbedder
from speaker_recognition.search.factory import create_search_backend
from speaker_recognition.search.numpy_search import NumPySearchBackend
from speaker_recognition.vad.factory import PassThroughVad, create_vad


def test_fake_and_local_factories_do_not_load_real_models(tmp_path):
    assert isinstance(create_embedder(EmbeddingConfig(provider="fake")), DeterministicFakeEmbedder)
    assert isinstance(create_vad(VadConfig(enabled=False)), PassThroughVad)
    assert isinstance(
        create_diarizer(DiarizationConfig(enabled=False), tmp_path),
        SingleSpeakerDiarizer,
    )
    assert isinstance(
        create_diarizer(
            DiarizationConfig(enabled=True, provider="fake"),
            tmp_path,
        ),
        FakeAlternatingDiarizer,
    )


def test_numpy_search_factory_uses_repository_catalog(demo_config):
    repository = MagicMock()
    repository.list_profiles.return_value = []
    repository.catalog_revision = 4

    backend = create_search_backend(demo_config, repository, "unit_test", 2)

    assert isinstance(backend, NumPySearchBackend)
    repository.list_profiles.assert_called_once_with("unit_test")


def test_explicit_config_path_takes_precedence_over_environment(tmp_path, monkeypatch):
    environment_config = tmp_path / "environment.yaml"
    explicit_config = tmp_path / "explicit.yaml"
    environment_config.write_text("audio: {target_sample_rate: 8000}\n", encoding="utf-8")
    explicit_config.write_text(
        "audio: {target_sample_rate: 22050}\nvad: {enabled: false}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("SPEAKER_CONFIG", str(environment_config))

    config = load_config(explicit_config)

    assert config.audio.target_sample_rate == 22050


def test_invalid_enrollment_duration_range_is_rejected():
    if "min_total_speech_seconds" in EnrollmentConfig.model_fields:
        values = {"min_total_speech_seconds": 20.0, "max_total_speech_seconds": 10.0}
        expected = "min_total_speech_seconds"
    else:
        values = {"min_reference_count": 5, "max_reference_count": 2}
        expected = "min_reference_count"

    with pytest.raises(ValidationError, match=expected):
        ApplicationConfig(enrollment=EnrollmentConfig(**values))


def test_search_duration_saturation_follows_enrollment_setting(demo_config):
    from speaker_recognition.pipeline.factory import create_services

    demo_config.enrollment.duration_saturation_seconds = 6.5
    services = create_services(demo_config)
    try:
        assert services.config.search.duration_saturation_seconds == pytest.approx(6.5)
        assert (
            services.search.config.duration_saturation_seconds == pytest.approx(6.5)
        )
    finally:
        services.close()
