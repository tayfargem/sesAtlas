from __future__ import annotations

import sys
from unittest.mock import MagicMock

import numpy as np
import pytest

from sa_core.exceptions import EmotionAnalysisError, ModelUnavailableError
from sa_emotion.base import EMOTION_LABELS
from sa_emotion.emotion2vec import (
    Emotion2VecEmotionAnalyzer,
    normalize_emotion_label,
    normalize_scores,
)


def test_normalize_emotion_label():
    assert normalize_emotion_label("anger") == "angry"
    assert normalize_emotion_label("happiness") == "happy"
    assert normalize_emotion_label("models/emotion_sad") == "sad"
    assert normalize_emotion_label("disgust") == "disgusted"
    assert normalize_emotion_label("fearful") == "fearful"
    assert normalize_emotion_label("surprised") == "surprised"
    assert normalize_emotion_label("neutral") == "neutral"
    assert normalize_emotion_label("unknown_x") == "unknown"
    assert normalize_emotion_label(None) == "unknown"


def test_normalize_scores():
    # Length mismatch
    with pytest.raises(EmotionAnalysisError, match="mismatched"):
        normalize_scores(["happy"], [0.1, 0.2])

    # Empty
    with pytest.raises(EmotionAnalysisError, match="mismatched"):
        normalize_scores([], [])

    # Non-numeric score
    with pytest.raises(EmotionAnalysisError, match="non-numeric"):
        normalize_scores(["happy"], ["not_a_number"])

    # Negative score
    with pytest.raises(EmotionAnalysisError, match="invalid score"):
        normalize_scores(["happy"], [-0.5])

    # Zero total score
    with pytest.raises(EmotionAnalysisError, match="no usable confidence scores"):
        normalize_scores(["happy"], [0.0])

    # Valid score normalization
    scores = normalize_scores(["happy", "sad", "neutral"], [2.0, 1.0, 1.0])
    assert set(scores.keys()) == set(EMOTION_LABELS)
    assert scores["happy"] == pytest.approx(0.5)
    assert scores["sad"] == pytest.approx(0.25)
    assert scores["neutral"] == pytest.approx(0.25)
    assert sum(scores.values()) == pytest.approx(1.0)


def test_emotion2vec_model_missing_and_load(tmp_path, monkeypatch):
    analyzer = Emotion2VecEmotionAnalyzer(tmp_path / "nonexistent", "cpu")
    assert analyzer.model_key == "emotion2vec:nonexistent"

    with pytest.raises(ModelUnavailableError, match="model is missing"):
        analyzer._load()

    # Model dir exists, funasr missing
    existing_dir = tmp_path / "existing"
    existing_dir.mkdir()
    analyzer2 = Emotion2VecEmotionAnalyzer(existing_dir, "cpu")

    monkeypatch.setitem(sys.modules, "funasr", None)
    with pytest.raises(ModelUnavailableError, match="FunASR is not installed"):
        analyzer2._load()

    # AutoModel exception
    fake_funasr = MagicMock()
    fake_funasr.AutoModel.side_effect = RuntimeError("GPU memory exhausted")
    monkeypatch.setitem(sys.modules, "funasr", fake_funasr)
    with pytest.raises(ModelUnavailableError, match="Could not load Emotion2Vec"):
        analyzer2._load()

    # Successful load and cache
    mock_model = MagicMock()
    fake_funasr.AutoModel.side_effect = None
    fake_funasr.AutoModel.return_value = mock_model
    loaded = analyzer2._load()
    assert loaded is mock_model
    # Warm up uses loaded model
    analyzer2.warm_up()


def test_emotion2vec_predict(tmp_path):
    analyzer = Emotion2VecEmotionAnalyzer(tmp_path, "cpu")
    mock_model = MagicMock()
    analyzer._model = mock_model

    # Bad sample rate
    with pytest.raises(EmotionAnalysisError, match="requires 16 kHz"):
        analyzer.predict(np.zeros(16000, dtype=np.float32), 8000)

    # Empty audio
    with pytest.raises(EmotionAnalysisError, match="empty or invalid"):
        analyzer.predict(np.array([], dtype=np.float32), 16000)

    # Non-finite audio
    with pytest.raises(EmotionAnalysisError, match="empty or invalid"):
        analyzer.predict(np.array([np.nan, 1.0], dtype=np.float32), 16000)

    # Model error
    mock_model.generate.side_effect = RuntimeError("Inference failed")
    with pytest.raises(EmotionAnalysisError, match="inference failed"):
        analyzer.predict(np.zeros(16000, dtype=np.float32), 16000)

    # Invalid payload
    mock_model.generate.side_effect = None
    mock_model.generate.return_value = "invalid payload"
    with pytest.raises(EmotionAnalysisError, match="unexpected payload"):
        analyzer.predict(np.zeros(16000, dtype=np.float32), 16000)

    # Success
    mock_model.generate.return_value = [{"labels": ["happy"], "scores": [1.0]}]
    result = analyzer.predict(np.zeros(16000, dtype=np.float32), 16000)
    assert result["happy"] == pytest.approx(1.0)


def test_emotion2vec_predict_batch(tmp_path):
    analyzer = Emotion2VecEmotionAnalyzer(tmp_path, "cpu", batch_size=2)
    mock_model = MagicMock()
    analyzer._model = mock_model

    # Empty batch
    assert analyzer.predict_batch([], 16000) == []

    # Bad sample rate
    with pytest.raises(EmotionAnalysisError, match="requires 16 kHz"):
        analyzer.predict_batch([np.zeros(16000, dtype=np.float32)], 8000)

    # Invalid audio in batch
    with pytest.raises(EmotionAnalysisError, match="empty or invalid"):
        analyzer.predict_batch([np.array([], dtype=np.float32)], 16000)

    # Batch with generate TypeError fallback (model doesn't take batch_size)
    def fake_generate(input, granularity, extract_embedding, batch_size=None):
        if batch_size is not None:
            raise TypeError("generate() got an unexpected keyword argument 'batch_size'")
        return [{"labels": ["happy"], "scores": [1.0]} for _ in input]

    mock_model.generate.side_effect = fake_generate
    audio_list = [np.zeros(16000, dtype=np.float32) for _ in range(3)]
    results = analyzer.predict_batch(audio_list, 16000)
    assert len(results) == 3
    assert all(r["happy"] == pytest.approx(1.0) for r in results)

    # Unexpected return size
    mock_model.generate.side_effect = None
    mock_model.generate.return_value = [
        {"labels": ["happy"], "scores": [1.0]}
    ]  # returns 1 for 2 inputs
    with pytest.raises(EmotionAnalysisError, match="unexpected payload"):
        analyzer.predict_batch(
            [np.zeros(16000, dtype=np.float32), np.zeros(16000, dtype=np.float32)], 16000
        )

    # Unexpected item in list
    mock_model.generate.return_value = ["not_a_dict"]
    with pytest.raises(EmotionAnalysisError, match="unexpected payload"):
        analyzer.predict_batch([np.zeros(16000, dtype=np.float32)], 16000)


def test_emotion2vec_stereo_downmix_to_mono(tmp_path):
    analyzer = Emotion2VecEmotionAnalyzer(tmp_path, "cpu")
    mock_model = MagicMock()
    analyzer._model = mock_model
    mock_model.generate.return_value = [{"labels": ["happy"], "scores": [1.0]}]

    stereo_audio = np.ones((2, 16000), dtype=np.float32)
    res = analyzer.predict(stereo_audio, 16000)

    assert res["happy"] == pytest.approx(1.0)
    passed_input = mock_model.generate.call_args.kwargs["input"]
    assert passed_input.shape == (16000,)


def test_emotion2vec_predict_batch_stereo_downmix(tmp_path):
    analyzer = Emotion2VecEmotionAnalyzer(tmp_path, "cpu")
    mock_model = MagicMock()
    analyzer._model = mock_model
    mock_model.generate.return_value = [{"labels": ["happy"], "scores": [1.0]}]

    stereo_audio = np.ones((2, 16000), dtype=np.float32)
    res = analyzer.predict_batch([stereo_audio], 16000)

    assert len(res) == 1
    assert res[0]["happy"] == pytest.approx(1.0)
    passed_chunk = mock_model.generate.call_args.kwargs["input"]
    assert len(passed_chunk) == 1
    assert passed_chunk[0].shape == (16000,)
