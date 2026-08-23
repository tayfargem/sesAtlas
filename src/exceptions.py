class SpeakerRecognitionError(Exception):
    """Base class for expected domain errors."""


class InvalidAudioError(SpeakerRecognitionError):
    pass


class NoSpeechDetectedError(SpeakerRecognitionError):
    pass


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
