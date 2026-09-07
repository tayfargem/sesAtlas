class SpeakerRecognitionError(Exception):
    """Base class for expected domain errors."""


class InvalidAudioError(SpeakerRecognitionError):
    pass


class NoSpeechDetectedError(SpeakerRecognitionError):
    def __init__(self, message: str, diagnostics: dict | None = None):
        super().__init__(message)
        self.diagnostics = diagnostics or {}


class SpeakerNotFoundError(SpeakerRecognitionError):
    pass


class EnrollmentValidationError(SpeakerRecognitionError):
    pass


class ModelUnavailableError(SpeakerRecognitionError):
    pass


class EmbeddingDimensionMismatchError(SpeakerRecognitionError):
    pass


class SearchIndexMismatchError(SpeakerRecognitionError):
    pass


class DiarizationError(SpeakerRecognitionError):
    pass


class EmotionAnalysisError(SpeakerRecognitionError):
    pass


class TranscriptionError(SpeakerRecognitionError):
    pass
