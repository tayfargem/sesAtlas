from __future__ import annotations

import csv
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from sa_app.benchmark.emotion import (
    _classification,
    _group_by,
    _sentiment,
    run_emotion_benchmark,
)
from sa_app.config.assembly import ApplicationConfig
from sa_emotion.types import (
    EmotionAnalysisResult,
    EmotionSummary,
    EmotionTrackResult,
    EmotionWindowResult,
)


def test_sentiment_grouping():
    assert _sentiment("happy") == "positive"
    assert _sentiment("angry") == "negative"
    assert _sentiment("sad") == "negative"
    assert _sentiment("neutral") == "neutral"
    assert _sentiment("completely_unknown_emotion") == "uncertain"


def test_classification_metrics_and_empty():
    empty_result = _classification([], "expected", "predicted")
    assert empty_result["accuracy"] == 0.0
    assert empty_result["balancedAccuracy"] == 0.0
    assert empty_result["macroF1"] == 0.0
    assert empty_result["perClass"] == {}

    rows = [
        {"expected": "happy", "predicted": "happy"},
        {"expected": "happy", "predicted": "sad"},
        {"expected": "sad", "predicted": "sad"},
        {"expected": "neutral", "predicted": "neutral"},
    ]
    result = _classification(rows, "expected", "predicted")
    assert result["accuracy"] == 0.75
    assert "happy" in result["perClass"]
    assert "sad" in result["perClass"]
    assert "neutral" in result["perClass"]
    assert result["confusionMatrix"]["happy"]["happy"] == 1
    assert result["confusionMatrix"]["happy"]["sad"] == 1


def test_group_by():
    rows = [{"cat": "a", "val": 1}, {"cat": "b", "val": 2}, {"cat": "a", "val": 3}]
    grouped = _group_by(rows, "cat")
    assert len(grouped["a"]) == 2
    assert len(grouped["b"]) == 1


def test_run_emotion_benchmark_manifest_validation(tmp_path):
    manifest = tmp_path / "bad_manifest.csv"
    manifest.write_text("speaker_id,path\n", encoding="utf-8")
    service = MagicMock()
    config = ApplicationConfig()

    with pytest.raises(ValueError, match="SER manifest must contain"):
        run_emotion_benchmark(service, config, manifest)


def test_run_emotion_benchmark_end_to_end(tmp_path):
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    (models_dir / "model-manifest.json").write_text(
        json.dumps({"emotion2vec_plus_large": {"revision": "rev123"}}),
        encoding="utf-8",
    )

    audio1 = tmp_path / "audio1.wav"
    audio2 = tmp_path / "audio2.wav"
    audio3 = tmp_path / "audio3.wav"
    audio1.write_bytes(b"dummy")
    audio2.write_bytes(b"dummy")
    audio3.write_bytes(b"dummy")

    manifest = tmp_path / "manifest.csv"
    with manifest.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["path", "label", "speaker_id", "condition"])
        writer.writeheader()
        writer.writerow(
            {"path": "audio1.wav", "label": "happy", "speaker_id": "spk1", "condition": "clean"}
        )
        writer.writerow(
            {"path": str(audio2), "label": "angry", "speaker_id": "spk2", "condition": "noisy"}
        )
        writer.writerow(
            {"path": str(audio3), "label": "neutral", "speaker_id": "spk3", "condition": "clean"}
        )

    summary1 = EmotionSummary(
        dominant_emotion="happy",
        dominant_emotion_score=0.9,
        emotion_scores={"happy": 0.9, "neutral": 0.1},
        dominant_sentiment="positive",
        sentiment_scores={"positive": 0.9, "neutral": 0.1},
    )
    window1 = EmotionWindowResult(
        start_seconds=0.0,
        end_seconds=1.5,
        speech_duration_seconds=1.5,
        status="analyzed",
        summary=summary1,
    )
    res1 = EmotionAnalysisResult(
        file=str(audio1),
        sample_rate=16000,
        channel_mode="mono",
        emotion_model="emotion2vec_plus_large",
        window_seconds=1.5,
        hop_seconds=1.5,
        tracks=[
            EmotionTrackResult(
                speaker_label="spk1", source_channel=0, summary=summary1, windows=[window1]
            )
        ],
        inference_ms=10.0,
    )

    summary2 = EmotionSummary(
        dominant_emotion="angry",
        dominant_emotion_score=0.8,
        emotion_scores={"angry": 0.8, "neutral": 0.2},
        dominant_sentiment="negative",
        sentiment_scores={"negative": 0.8, "neutral": 0.2},
    )
    window2 = EmotionWindowResult(
        start_seconds=0.0,
        end_seconds=2.0,
        speech_duration_seconds=2.0,
        status="analyzed",
        summary=summary2,
    )
    res2 = EmotionAnalysisResult(
        file=str(audio2),
        sample_rate=16000,
        channel_mode="mono",
        emotion_model="emotion2vec_plus_large",
        window_seconds=2.0,
        hop_seconds=2.0,
        tracks=[
            EmotionTrackResult(
                speaker_label="spk2", source_channel=0, summary=summary2, windows=[window2]
            )
        ],
        inference_ms=10.0,
    )

    # audio3 returns no analyzable speech
    res3 = EmotionAnalysisResult(
        file=str(audio3),
        sample_rate=16000,
        channel_mode="mono",
        emotion_model="emotion2vec_plus_large",
        window_seconds=1.0,
        hop_seconds=1.0,
        tracks=[],
        inference_ms=10.0,
    )

    def fake_analyze(path):
        p = Path(path)
        if p.name == "audio1.wav":
            return res1
        elif p.name == "audio2.wav":
            return res2
        else:
            return res3

    service = MagicMock()
    service.model_key = "emotion2vec_plus_large"
    service.analyze_audio.side_effect = fake_analyze

    config = ApplicationConfig()
    config = config.model_copy(
        update={
            "paths": config.paths.model_copy(update={"models": str(models_dir)}),
            "emotion": config.emotion.model_copy(update={"model": "emotion2vec_plus_large"}),
        }
    )

    report = run_emotion_benchmark(service, config, manifest)

    assert report["kind"] == "speech-emotion-recognition"
    assert report["model"] == "emotion2vec_plus_large"
    assert report["modelRevision"] == "rev123"
    assert report["rows"] == 2
    assert len(report["errors"]) == 1
    assert report["errors"][0]["path"] == str(audio3)
    assert "No analyzable speech window" in report["errors"][0]["detail"]
    assert "clean" in report["conditions"]
    assert "noisy" in report["conditions"]
    assert report["classification"]["accuracy"] == 1.0
