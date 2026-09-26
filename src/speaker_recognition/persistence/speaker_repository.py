"""Compatibility shim: this module now lives in :mod:`sa_speaker.persistence.speaker_repository`."""

from sa_speaker.persistence.speaker_repository import (
    ROBOT_SPEAKER_ID,
    EmbeddingDimensionMismatchError,
    SpeakerNotFoundError,
    SpeakerProfile,
    SpeakerReference,
    SpeakerRepository,
    normalize_l2,
    normalize_l2_batch,
)

__all__ = [
    "EmbeddingDimensionMismatchError",
    "ROBOT_SPEAKER_ID",
    "SpeakerNotFoundError",
    "SpeakerProfile",
    "SpeakerReference",
    "SpeakerRepository",
    "normalize_l2",
    "normalize_l2_batch",
]
