from pathlib import Path

import pytest

from speaker_recognition.config import load_config
from speaker_recognition.emotion import create_emotion_service


@pytest.mark.integration
def test_real_emotion2vec_provider_if_weights_and_sample_exist():
    model = Path("models/emotion2vec/emotion2vec_plus_base/model.pt")
    sample = Path("data/ser-smoke/source/1001_DFA_HAP_XX.wav")
    if not model.is_file() or not sample.is_file():
        pytest.skip("Local Emotion2Vec model or CREMA-D smoke sample is unavailable")

    service = create_emotion_service(
        load_config(
            "config/base.yaml",
            [
                "app.mode=emotion",
                "app.device=cpu",
                "paths.database=data/database/ser-benchmark.db",
                "paths.index=data/indexes/ser-benchmark.faiss",
                "audio.prefer_channel_separation=false",
                "vad.enabled=false",
                "embedding.provider=fake",
                "embedding.model=deterministic",
                "embedding.device=cpu",
                "embedding.min_segment_seconds=0.1",
                "emotion.device=cpu",
                "emotion.min_speech_seconds=0.5",
                "search.enabled=false",
                "search.backend=numpy",
                "search.metric=cosine",
                "search.on_mismatch=rebuild",
                "identification.enabled=false",
                "enrollment.aggregation=centroid",
                "enrollment.min_total_speech_seconds=0.1",
                "benchmark.enabled=true",
                "benchmark.warmup_runs=1",
                "benchmark.test_runs=1",
                "benchmark.models=emotion2vec_plus_base",
            ],
        )
    )
    result = service.analyze_audio(sample)
    summary = result.tracks[0].summary

    assert summary is not None
    assert set(summary.emotion_scores) == {
        "angry",
        "disgusted",
        "fearful",
        "happy",
        "neutral",
        "other",
        "sad",
        "surprised",
        "unknown",
    }
    assert sum(summary.emotion_scores.values()) == pytest.approx(1.0)
    assert summary.dominant_emotion == "happy"
