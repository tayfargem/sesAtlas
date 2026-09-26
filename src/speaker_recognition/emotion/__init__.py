"""Compatibility shim: this package now lives in :mod:`sa_emotion`.

`create_emotion_service` and `analyze_audio` are host-layer composition — they
choose the concrete VAD and diarization backends and read the configuration —
so they now live in :mod:`sa_app.orchestration`. `sa_emotion` itself is
constructible with plain numpy windowing and no collaborators at all.
"""

from sa_app.orchestration import analyze_audio, create_emotion_service
from sa_emotion import (
    EMOTION_LABELS,
    SENTIMENT_GROUPS,
    DeterministicFakeEmotionAnalyzer,
    Emotion2VecEmotionAnalyzer,
    EmotionAnalysisResult,
    EmotionAnalysisService,
    EmotionAnalyzer,
    EmotionConfig,
    EmotionSummary,
    EmotionTrackResult,
    EmotionWindowResult,
    normalize_emotion_label,
    normalize_scores,
    summarize_scores,
    window_bounds,
)

__all__ = [
    "EMOTION_LABELS",
    "SENTIMENT_GROUPS",
    "DeterministicFakeEmotionAnalyzer",
    "Emotion2VecEmotionAnalyzer",
    "EmotionAnalysisResult",
    "EmotionAnalysisService",
    "EmotionAnalyzer",
    "EmotionConfig",
    "EmotionSummary",
    "EmotionTrackResult",
    "EmotionWindowResult",
    "analyze_audio",
    "create_emotion_service",
    "normalize_emotion_label",
    "normalize_scores",
    "summarize_scores",
    "window_bounds",
]
