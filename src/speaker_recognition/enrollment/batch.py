"""Compatibility shim: this module now lives in :mod:`sa_speaker.enrollment.batch`."""

from sa_speaker.enrollment.batch import (
    AUDIO_EXTENSIONS,
    BatchEnrollmentEntry,
    BatchEnrollmentItemResult,
    BatchEnrollmentResult,
    EnrollmentValidationError,
    SpeakerRecognitionError,
    enroll_batch,
    entries_from_directory,
    entries_from_external_mapping,
    entries_from_manifest,
)

__all__ = [
    "AUDIO_EXTENSIONS",
    "BatchEnrollmentEntry",
    "BatchEnrollmentItemResult",
    "BatchEnrollmentResult",
    "EnrollmentValidationError",
    "SpeakerRecognitionError",
    "enroll_batch",
    "entries_from_directory",
    "entries_from_external_mapping",
    "entries_from_manifest",
]
