class SpeakerRecognitionError(Exception):
    """Base class for expected domain errors."""


class InvalidAudioError(SpeakerRecognitionError):
    pass


class AudioSkippedError(SpeakerRecognitionError):
    """Raised when preprocessing deliberately skips a file (e.g. too short/small)."""

    def __init__(self, message: str, code: str = "SKIPPED") -> None:
        super().__init__(message)
        self.code = code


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
    """The on-disk search index does not match the database or the configuration.

    ``reason`` states which kind of divergence this is, so callers branch on a
    value instead of recognising English wording inside a message. Rebuilding is
    lossless for a format or model change but can discard a catalog the operator
    expected to be authoritative, which is why the distinction has to be typed.
    """

    #: Required index files are absent, so there is nothing to compare against.
    MISSING_FILES = "missing_files"
    #: Files are readable but were written by an older index format (scoring
    #: version); rebuilding them is lossless and needs no operator decision.
    METADATA = "metadata"
    #: The index was built for a different profile mode (centroid vs references).
    PROFILE_MODE = "profile_mode"
    #: Files are readable but describe a different model, dimension, metric or
    #: index flavor than configured. Rebuilding is lossless, but an operator
    #: running ``on_mismatch=fail`` asked to be told before the on-disk index
    #: is replaced, so this reason is not silently rebuildable.
    MODEL_CONFIG = "model_config"
    #: The database and the index disagree on catalog revision or vector counts.
    CATALOG_DIVERGENCE = "catalog_divergence"

    def __init__(self, message: str, *, reason: str = METADATA) -> None:
        super().__init__(message)
        self.reason = reason


class DiarizationError(SpeakerRecognitionError):
    pass


class EmotionAnalysisError(SpeakerRecognitionError):
    pass


class TranscriptionError(SpeakerRecognitionError):
    pass


class SynthesisError(SpeakerRecognitionError):
    pass


class SynthesisBusyError(SpeakerRecognitionError):
    """Another synthesis is already running (single-slot, non-blocking)."""


class DatabaseCorruptionError(SpeakerRecognitionError):
    """The persistent catalog storage is unreadable or corrupt and must be restored.

    Raised when opening the SQLite catalog fails on a damaged file instead of
    the raw ``sqlite3.DatabaseError``. The message carries the database path,
    a best-effort ``PRAGMA integrity_check`` verdict and the restore guidance,
    so an operator at 2 a.m. gets an action rather than a traceback.
    """
