"""Compatibility shim: this module now lives in :mod:`sa_speaker.enrollment.dedup`."""

from sa_speaker.enrollment.dedup import (
    DuplicateCluster,
    DuplicatePair,
    SpeakerManagementConfig,
    SpeakerNotFoundError,
    SpeakerProfile,
    SpeakerReference,
    SpeakerRepository,
    SpeakerSearchBackend,
    detect_duplicates,
    merge_cluster,
    query_from_vector,
    serialize_duplicate_cluster,
    serialize_duplicate_pair,
)

__all__ = [
    "DuplicateCluster",
    "DuplicatePair",
    "SpeakerManagementConfig",
    "SpeakerNotFoundError",
    "SpeakerProfile",
    "SpeakerReference",
    "SpeakerRepository",
    "SpeakerSearchBackend",
    "detect_duplicates",
    "merge_cluster",
    "query_from_vector",
    "serialize_duplicate_cluster",
    "serialize_duplicate_pair",
]
