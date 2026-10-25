from unittest.mock import MagicMock

import numpy as np
import pytest
from config_factory import updated
from pydantic import ValidationError

from sa_app.config.assembly import ApplicationConfig
from sa_app.config.loader import load_config
from sa_core.config.models import (
    DiarizationConfig,
    VadConfig,
)
from sa_core.diarization import (
    FakeAlternatingDiarizer,
    SingleSpeakerDiarizer,
    create_diarizer,
)
from sa_core.exceptions import ModelUnavailableError
from sa_core.types import AudioStream
from sa_core.vad import PassThroughVad, create_vad
from sa_core.vad.firered_vad import FireRedVoiceActivityDetector
from sa_core.vad.placeholders import PlaceholderVoiceActivityDetector
from sa_core.vad.ten_vad import TenVadVoiceActivityDetector
from sa_speaker.config import (
    EmbeddingConfig,
    EnrollmentConfig,
)
from sa_speaker.embedding.factory import create_embedder
from sa_speaker.embedding.fake import DeterministicFakeEmbedder
from sa_speaker.search.factory import create_search_backend
from sa_speaker.search.numpy_search import NumPySearchBackend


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
    from sa_core.diarization.nemo_diarizer import NemoDiarizer
    from sa_core.diarization.pyannote_diarizer import PyAnnoteDiarizer

    assert isinstance(
        create_diarizer(DiarizationConfig(enabled=True, provider="pyannote"), tmp_path),
        PyAnnoteDiarizer,
    )
    assert isinstance(
        create_diarizer(DiarizationConfig(enabled=True, provider="nemo"), tmp_path),
        NemoDiarizer,
    )


def test_vad_factory_selects_firered_without_loading(tmp_path):
    detector = create_vad(VadConfig(provider="firered", model_dir=tmp_path))
    # Constructing the backend must not import fireredvad or touch the snapshot.
    assert isinstance(detector, FireRedVoiceActivityDetector)


def test_vad_factory_selects_ten_without_loading():
    detector = create_vad(VadConfig(provider="ten"))
    # Constructing the backend must not import the ten_vad package.
    assert isinstance(detector, TenVadVoiceActivityDetector)


@pytest.mark.parametrize("provider", ["pyannote", "webrtc"])
def test_vad_placeholder_refuses_at_use(provider):
    detector = create_vad(VadConfig(provider=provider))
    assert isinstance(detector, PlaceholderVoiceActivityDetector)
    with pytest.raises(ModelUnavailableError, match="placeholder"):
        detector.warm_up()
    with pytest.raises(ModelUnavailableError, match="placeholder"):
        detector.detect(AudioStream("mono", np.zeros(16_000, dtype=np.float32), 16_000))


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
    from sa_app.orchestration.services import create_services

    demo_config = updated(demo_config, enrollment={"duration_saturation_seconds": 6.5})
    services = create_services(demo_config)
    try:
        assert services.config.search.duration_saturation_seconds == pytest.approx(6.5)
        assert services.search.config.duration_saturation_seconds == pytest.approx(6.5)
    finally:
        services.close()
