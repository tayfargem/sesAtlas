from pathlib import Path

from speaker_recognition.audio import AudioPreprocessor
from speaker_recognition.config.models import ApplicationConfig
from speaker_recognition.diarization import create_diarizer
from speaker_recognition.exceptions import ModelUnavailableError
from speaker_recognition.vad import create_vad

from .emotion2vec import Emotion2VecEmotionAnalyzer
from .fake import DeterministicFakeEmotionAnalyzer
from .service import EmotionAnalysisService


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
