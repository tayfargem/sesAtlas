from pathlib import Path

from sa_tts import TTSConfig


def test_tts_config_defaults_match_contract():
    config = TTSConfig()
    assert config.enabled is False
    assert config.provider == "antalia"
    assert config.max_characters > 0
    assert config.timeout_seconds > 0
    assert isinstance(config.runtime_directory, Path)
    assert isinstance(config.output_directory, Path)
