"""Emotion service composition: engine service plus concrete VAD/diarization.

`sa_emotion.EmotionAnalysisService` treats voice activity detection and
diarization as optional collaborators, so this module — not the engine — is what
decides which backend implements them for a given configuration.
"""

from pathlib import Path
from typing import Protocol

from sa_core.audio import AudioPreprocessor
from sa_core.config.models import AudioConfig, DiarizationConfig, PathsConfig, VadConfig
from sa_core.diarization import create_diarizer
from sa_core.exceptions import ModelUnavailableError
from sa_core.vad import create_vad
from sa_emotion import (
    DeterministicFakeEmotionAnalyzer,
    Emotion2VecEmotionAnalyzer,
    EmotionAnalysisResult,
    EmotionAnalysisService,
    EmotionAnalyzer,
    EmotionConfig,
)


class EmotionSettings(Protocol):
    """The configuration surface the emotion factory reads.

    Structural, so this factory works with `ApplicationConfig` and with any
    object carrying the same sections (tests, benchmark profiles). Read-only
    members, because the settings trees are frozen.
    """

    @property
    def audio(self) -> AudioConfig: ...

    @property
    def vad(self) -> VadConfig: ...

    @property
    def diarization(self) -> DiarizationConfig: ...

    @property
    def emotion(self) -> EmotionConfig: ...

    @property
    def paths(self) -> PathsConfig: ...


def _create_analyzer(config: EmotionConfig, models_dir: Path) -> EmotionAnalyzer:
    if config.provider == "fake":
        return DeterministicFakeEmotionAnalyzer()
    return Emotion2VecEmotionAnalyzer(models_dir / "emotion2vec" / config.model, config.device)


def create_emotion_service(config: EmotionSettings) -> EmotionAnalysisService:
    if not config.emotion.enabled:
        raise ModelUnavailableError("Emotion analysis is disabled by configuration")
    models = Path(config.paths.models)
    return EmotionAnalysisService(
        config.emotion,
        AudioPreprocessor(config.audio),
        _create_analyzer(config.emotion, models),
        vad=create_vad(config.vad, device=config.emotion.device),
        diarizer=create_diarizer(config.diarization, models, device=config.emotion.device),
        diarization_enabled=config.diarization.enabled,
    )


def analyze_audio(
    file_path: str | Path,
    config: EmotionSettings | str | Path | None = None,
) -> EmotionAnalysisResult:
    """Analyze one file with a loaded configuration, or a path to a config profile.

    The headless entry point: it reads the configuration the way the CLI and the
    API do, then composes the service. The engine itself never loads config.
    """
    from sa_app.config import load_config

    # `None` means "load the default profile", as everywhere else in the codebase.
    settings: EmotionSettings = (
        load_config(config) if config is None or isinstance(config, str | Path) else config
    )
    return create_emotion_service(settings).analyze_audio(file_path)
