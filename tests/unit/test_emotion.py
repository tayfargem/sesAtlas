from pathlib import Path

import numpy as np
import pytest
from config_factory import updated

from sa_app.config.assembly import ApplicationConfig
from sa_app.orchestration import create_emotion_service
from sa_core.exceptions import EmotionAnalysisError, ModelUnavailableError
from sa_emotion import summarize_scores, window_bounds
from sa_emotion.base import EMOTION_LABELS
from sa_emotion.emotion2vec import (
    Emotion2VecEmotionAnalyzer,
    normalize_emotion_label,
    normalize_scores,
)


def test_emotion_labels_and_derived_sentiment_are_normalized():
    scores = normalize_scores(
        ["生气/angry", "开心/happy", "中立/neutral", "难过/sad", ""],
        [0.2, 0.3, 0.1, 0.25, 0.15],
    )
    summary = summarize_scores(scores)

    assert normalize_emotion_label("恐惧/fearful") == "fearful"
    assert summary.dominant_emotion == "happy"
    assert summary.dominant_sentiment == "negative"
    assert summary.sentiment_scores == pytest.approx(
        {"positive": 0.3, "negative": 0.45, "neutral": 0.1, "uncertain": 0.15}
    )


def test_all_zero_emotion_scores_report_unknown_signal():
    summary = summarize_scores({"angry": 0.0, "happy": 0.0})

    assert summary.dominant_emotion == "unknown"
    assert summary.dominant_emotion_score == 0.0
    assert summary.dominant_sentiment == "uncertain"
    assert summary.emotion_scores == {label: 0.0 for label in EMOTION_LABELS}


def test_invalid_emotion_scores_are_rejected():
    with pytest.raises(EmotionAnalysisError, match="invalid score"):
        normalize_scores(["happy"], [float("nan")])
    with pytest.raises(EmotionAnalysisError, match="mismatched"):
        normalize_scores(["happy"], [])


def test_emotion_windowing_includes_short_audio_and_final_tail():
    assert window_bounds(4.0, 10.0, 5.0) == [(0.0, 4.0)]
    assert window_bounds(21.0, 10.0, 5.0) == [
        (0.0, 10.0),
        (5.0, 15.0),
        (10.0, 20.0),
        (11.0, 21.0),
    ]


def test_emotion_config_rejects_invalid_window_relationships():
    with pytest.raises(ValueError, match="hop_seconds"):
        ApplicationConfig.model_validate({"emotion": {"window_seconds": 5, "hop_seconds": 6}})


def test_fake_emotion_service_analyzes_stereo_tracks(demo_config, tone_factory):
    demo_config = updated(demo_config, audio={"channel_mode": "split_channels"})
    path = tone_factory("stereo.wav", 440, duration=0.5, stereo=True)
    result = create_emotion_service(demo_config).analyze_audio(path)

    assert result.channel_mode == "split_channels"
    assert [track.speaker_label for track in result.tracks] == ["CHANNEL_0", "CHANNEL_1"]
    assert all(track.summary is not None for track in result.tracks)
    assert all(track.windows[0].status == "analyzed" for track in result.tracks)


def test_short_speech_is_reported_without_model_inference(demo_config, tone_factory):
    demo_config = updated(demo_config, emotion={"min_speech_seconds": 1.0})
    path = tone_factory("short.wav", 440, duration=0.2)
    result = create_emotion_service(demo_config).analyze_audio(path)

    assert result.tracks[0].summary is None
    assert result.tracks[0].windows[0].status == "insufficient_speech"


def test_emotion2vec_is_lazy_and_reports_missing_local_model(tmp_path: Path):
    analyzer = Emotion2VecEmotionAnalyzer(tmp_path / "missing", "cpu")

    with pytest.raises(ModelUnavailableError, match="download_models.py"):
        analyzer.predict(np.zeros(16_000, dtype=np.float32), 16_000)


def test_fake_emotion_service_analyzes_in_memory_audio_data(demo_config):
    demo_config = updated(demo_config, audio={"channel_mode": "split_channels"})
    from sa_core.types import AudioData

    audio_data = AudioData(
        samples=np.zeros((2, 8_000), dtype=np.float32),
        sample_rate=8_000,
    )
    result = create_emotion_service(demo_config).analyze_audio(audio_data)

    assert result.channel_mode == "split_channels"
    assert len(result.tracks) == 2
    assert result.file == "live_window.wav"


def test_fake_emotion_service_accepts_precomputed_tracks(demo_config):
    from sa_core.types import AudioStream, SpeechSegment

    service = create_emotion_service(demo_config)
    stream = AudioStream(
        label="STREAM_0",
        samples=np.zeros(16_000, dtype=np.float32),
        sample_rate=16_000,
        source_channel=0,
    )
    tracks = [(stream, "SPEAKER_0", [SpeechSegment(0.0, 1.0)])]
    result = service.analyze_audio("dummy.wav", precomputed_tracks=tracks, sample_rate=16_000)

    assert len(result.tracks) == 1
    assert result.tracks[0].speaker_label == "SPEAKER_0"
    assert result.sample_rate == 16_000
