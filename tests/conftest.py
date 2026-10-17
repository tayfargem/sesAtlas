from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from sa_app.config import load_config

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def demo_config(tmp_path: Path):
    config = load_config(
        ROOT / "config" / "base.yaml",
        [
            "app.device=cpu",
            "paths.database=data/database/demo.db",
            "paths.index=data/indexes/demo.faiss",
            "audio.prefer_channel_separation=false",
            "audio.max_duration_seconds=25",
            "audio.min_file_duration_seconds=0",
            "audio.min_file_size_bytes=0",
            "vad.enabled=false",
            "embedding.provider=fake",
            "embedding.model=deterministic",
            "embedding.device=cpu",
            "embedding.min_segment_seconds=0.1",
            "emotion.provider=fake",
            "emotion.device=cpu",
            "emotion.min_speech_seconds=0.1",
            "search.backend=numpy",
            "search.metric=cosine",
            "search.on_mismatch=rebuild",
            "enrollment.aggregation=centroid",
            "enrollment.min_total_speech_seconds=0.1",
            "benchmark.warmup_runs=1",
            "benchmark.test_runs=5",
            "benchmark.models=fake_deterministic",
            "api.expose_embeddings=true",
            "api.inference_executor=inline",
        ],
    ).model_copy(deep=True)
    # The trees are frozen, so remapping the durable-state paths happens as
    # one immutable overlay instead of eight assignments into the shared tree.
    config = config.model_copy(
        update={
            "paths": config.paths.model_copy(
                update={
                    "database": tmp_path / "speakers.db",
                    "index": tmp_path / "speakers.faiss",
                    "models": tmp_path / "models",
                    "enrollment": tmp_path / "enrollment",
                    "data_sources": tmp_path / "data-sources.json",
                    # The decision audit log is append-only durable state: without remapping,
                    # records leak between tests (and between runs) through the shared
                    # data/audit/decisions.jsonl and the audit-trail tests flake.
                    "decision_audit": tmp_path / "decisions.jsonl",
                    "reports": tmp_path / "reports",
                }
            ),
            "benchmark": config.benchmark.model_copy(
                update={"history_directory": tmp_path / "benchmark-history"}
            ),
            "api": config.api.model_copy(
                update={
                    "allow_local_file_dialog": True,
                    "allowed_data_roots": [tmp_path],
                }
            ),
        }
    )
    return config


def write_tone(
    path: Path, frequency: float, duration: float = 0.5, stereo: bool | str = False
) -> Path:
    sample_rate = 16000
    time = np.arange(int(sample_rate * duration), dtype=np.float32) / sample_rate
    tone = (0.4 * np.sin(2 * np.pi * frequency * time)).astype(np.float32)
    if stereo == "identical":
        value = np.column_stack((tone, tone))
    elif stereo:
        value = np.column_stack((tone, -tone))
    else:
        value = tone
    sf.write(path, value, sample_rate)
    return path


@pytest.fixture
def tone_factory(tmp_path: Path):
    def factory(name: str, frequency: float, duration: float = 0.5, stereo: bool | str = False):
        return write_tone(tmp_path / name, frequency, duration, stereo)

    return factory
