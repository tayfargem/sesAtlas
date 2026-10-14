from pathlib import Path

import pytest

from sa_tts import TTSConfig
from sa_tts.config import SUPPORTED_SAMPLE_RATES


def test_tts_config_defaults_match_contract():
    config = TTSConfig()
    assert config.enabled is False
    assert config.provider == "antalia_mini"
    assert config.model == "cloud0day3/antalia-mini"
    assert config.model_revision and config.model_revision != "main"
    assert config.model_directory is None
    assert config.variant == "fp32"
    assert config.sample_rate == 48000
    assert config.steps == 8
    assert config.cfg > 0
    assert config.speed > 0
    assert config.seed is None
    assert config.max_characters > 0
    assert config.retention_days >= 1
    assert config.timeout_seconds > 0
    assert isinstance(config.output_directory, Path)


def test_tts_config_rejects_unsupported_sample_rate():
    with pytest.raises(ValueError):
        TTSConfig(sample_rate=44100)


@pytest.mark.parametrize("rate", SUPPORTED_SAMPLE_RATES)
def test_tts_config_accepts_supported_sample_rates(rate):
    assert TTSConfig(sample_rate=rate).sample_rate == rate


def test_tts_config_rejects_out_of_range_steps():
    with pytest.raises(ValueError):
        TTSConfig(steps=0)
    with pytest.raises(ValueError):
        TTSConfig(steps=9)
