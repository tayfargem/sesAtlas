"""Compatibility shim: this package now lives in :mod:`sa_stt`."""

from sa_stt import (
    STTConfig,
    STTResult,
    TranscriptionService,
    TranscriptSegment,
    TurkishSTTEngine,
    create_transcription_service,
)

__all__ = [
    "STTConfig",
    "STTResult",
    "TranscriptSegment",
    "TranscriptionService",
    "TurkishSTTEngine",
    "create_transcription_service",
]
