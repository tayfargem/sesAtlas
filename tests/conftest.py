from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from speaker_recognition.config import load_config


@pytest.fixture
def demo_config(tmp_path: Path):
    config = load_config("config/application-demo.yaml").model_copy(deep=True)
    config.paths.database = tmp_path / "speakers.db"
    config.paths.index = tmp_path / "speakers.faiss"
    config.paths.models = tmp_path / "models"
    config.paths.enrollment = tmp_path / "enrollment"
    config.benchmark.history_directory = tmp_path / "benchmark-history"
    return config


def write_tone(path: Path, frequency: float, duration: float = 0.5, stereo: bool = False) -> Path:
    sample_rate = 16000
    time = np.arange(int(sample_rate * duration), dtype=np.float32) / sample_rate
    tone = (0.4 * np.sin(2 * np.pi * frequency * time)).astype(np.float32)
    value = np.column_stack((tone, -tone)) if stereo else tone
    sf.write(path, value, sample_rate)
    return path


@pytest.fixture
def tone_factory(tmp_path: Path):
    def factory(name: str, frequency: float, duration: float = 0.5, stereo: bool = False):
        return write_tone(tmp_path / name, frequency, duration, stereo)

    return factory
