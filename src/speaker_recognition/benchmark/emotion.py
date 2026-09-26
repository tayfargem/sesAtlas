"""Compatibility shim: this module now lives in :mod:`sa_app.benchmark.emotion`."""

from sa_app.benchmark.emotion import (
    SENTIMENT_GROUPS,
    ApplicationConfig,
    EmotionAnalysisService,
    run_emotion_benchmark,
)

__all__ = [
    "ApplicationConfig",
    "EmotionAnalysisService",
    "SENTIMENT_GROUPS",
    "run_emotion_benchmark",
]
