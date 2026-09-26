"""Compatibility shim: this module now lives in :mod:`sa_core.diarization.postprocess`."""

from sa_core.diarization.postprocess import (
    DiarizedSegment,
    SpeechSegment,
    defaultdict,
    intersect_diarization,
    pairwise,
    resolve_overlaps,
)

__all__ = [
    "DiarizedSegment",
    "SpeechSegment",
    "defaultdict",
    "intersect_diarization",
    "pairwise",
    "resolve_overlaps",
]
