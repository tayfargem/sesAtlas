import pytest
from pydantic import ValidationError

from speaker_recognition.config import load_config
from speaker_recognition.config.models import ApplicationConfig


def test_all_shipped_configs_validate():
    for path in (
        "config/application.yaml",
        "config/application-demo.yaml",
        "config/application-full.yaml",
        "config/application-benchmark.yaml",
        "config/application-docker.yaml",
    ):
        assert load_config(path).audio.target_sample_rate == 16000


def test_invalid_speaker_range_is_rejected():
    with pytest.raises(ValidationError):
        ApplicationConfig.model_validate({"diarization": {"min_speakers": 4, "max_speakers": 2}})


@pytest.mark.parametrize("backend", ["numpy", "faiss"])
def test_search_backend_variants(backend):
    config = ApplicationConfig.model_validate({"search": {"backend": backend}})
    assert config.search.backend == backend


@pytest.mark.parametrize("mode", ["mono", "split_channels", "auto"])
def test_channel_modes(mode):
    config = ApplicationConfig.model_validate({"audio": {"channel_mode": mode}})
    assert config.audio.channel_mode == mode
