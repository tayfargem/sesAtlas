"""Compatibility shim: this module now lives in :mod:`sa_emotion.emotion2vec`."""

from sa_emotion.emotion2vec import (
    Emotion2VecEmotionAnalyzer,
    EmotionAnalysisError,
    ModelUnavailableError,
    normalize_emotion_label,
    normalize_scores,
    resolve_device,
)

__all__ = [
    "Emotion2VecEmotionAnalyzer",
    "EmotionAnalysisError",
    "ModelUnavailableError",
    "normalize_emotion_label",
    "normalize_scores",
    "resolve_device",
]
