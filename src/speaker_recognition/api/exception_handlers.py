"""Compatibility shim: this module now lives in :mod:`sa_app.api.exception_handlers`."""

from sa_app.api.exception_handlers import (
    AudioSkippedError,
    DiarizationError,
    EmbeddingDimensionMismatchError,
    EmotionAnalysisError,
    EnrollmentValidationError,
    InvalidAudioError,
    ModelUnavailableError,
    NoSpeechDetectedError,
    SearchIndexMismatchError,
    SpeakerNotFoundError,
    SpeakerRecognitionError,
    TranscriptionError,
    register_handlers,
)

__all__ = [
    "AudioSkippedError",
    "DiarizationError",
    "EmbeddingDimensionMismatchError",
    "EmotionAnalysisError",
    "EnrollmentValidationError",
    "InvalidAudioError",
    "ModelUnavailableError",
    "NoSpeechDetectedError",
    "SearchIndexMismatchError",
    "SpeakerNotFoundError",
    "SpeakerRecognitionError",
    "TranscriptionError",
    "register_handlers",
]
