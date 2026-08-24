from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from speaker_recognition.config import load_config

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def demo_config(tmp_path: Path):
    config = load_config(ROOT / "config" / "application-demo.yaml").model_copy(deep=True)
    config.paths.database = tmp_path / "speakers.db"
    config.paths.index = tmp_path / "speakers.faiss"
    config.paths.models = tmp_path / "models"
    config.paths.enrollment = tmp_path / "enrollment"
    config.paths.data_sources = tmp_path / "data-sources.json"
    config.benchmark.history_directory = tmp_path / "benchmark-history"
    config.api.allow_local_file_dialog = True
    config.api.allowed_data_roots = [tmp_path]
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
