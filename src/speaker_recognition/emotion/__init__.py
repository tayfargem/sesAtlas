from pathlib import Path

from speaker_recognition.config import ApplicationConfig, load_config

from .base import EMOTION_LABELS, EmotionAnalyzer
from .factory import create_emotion_service
from .service import EmotionAnalysisService, summarize_scores, window_bounds


def analyze_audio(
    file_path: str | Path,
    config: ApplicationConfig | str | Path | None = None,
):
    selected = config if isinstance(config, ApplicationConfig) else load_config(config)
    return create_emotion_service(selected).analyze_audio(file_path)


__all__ = [
    "EMOTION_LABELS",
    "EmotionAnalysisService",
    "EmotionAnalyzer",
    "analyze_audio",
    "create_emotion_service",
    "summarize_scores",
    "window_bounds",
]
