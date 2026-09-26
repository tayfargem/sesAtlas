"""Compatibility shim: this module now lives in :mod:`sa_core.exceptions`."""

from sa_core.exceptions import (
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
]
