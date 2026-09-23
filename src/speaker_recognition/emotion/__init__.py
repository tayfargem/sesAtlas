from pathlib import Path

from speaker_recognition.audio import AudioPreprocessor
from speaker_recognition.config import ApplicationConfig, load_config
from speaker_recognition.diarization import create_diarizer
from speaker_recognition.exceptions import ModelUnavailableError
from speaker_recognition.vad import create_vad

from .base import EMOTION_LABELS, EmotionAnalyzer
from .emotion2vec import Emotion2VecEmotionAnalyzer
from .fake import DeterministicFakeEmotionAnalyzer
from .service import EmotionAnalysisService, summarize_scores, window_bounds


def create_emotion_service(config: ApplicationConfig) -> EmotionAnalysisService:
    if not config.emotion.enabled:
        raise ModelUnavailableError("Emotion analysis is disabled by configuration")
    analyzer = (
        DeterministicFakeEmotionAnalyzer()
        if config.emotion.provider == "fake"
        else Emotion2VecEmotionAnalyzer(
            Path(config.paths.models) / "emotion2vec" / config.emotion.model,
            config.emotion.device,
        )
    )
    return EmotionAnalysisService(
        config.emotion,
        AudioPreprocessor(config.audio),
        create_vad(config.vad),
        create_diarizer(config.diarization, config.paths.models),
        analyzer,
        diarization_enabled=config.diarization.enabled,
    )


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
