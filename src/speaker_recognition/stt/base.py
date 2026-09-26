"""Compatibility shim: this module now lives in :mod:`sa_stt.base`."""

from sa_stt.base import (
    STTResult,
    TranscriptSegment,
    TurkishSTTEngine,
)

__all__ = [
    "STTResult",
    "TranscriptSegment",
    "TurkishSTTEngine",
]
