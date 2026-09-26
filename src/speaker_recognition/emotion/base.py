"""Compatibility shim: this module now lives in :mod:`sa_emotion.base`."""

from sa_emotion.base import (
    EMOTION_LABELS,
    EmotionAnalyzer,
)

__all__ = [
    "EMOTION_LABELS",
    "EmotionAnalyzer",
]
