"""Turkish speech-to-text engine.

`sa_stt` owns transcription only: the engine ABC, the provider adapters
(Faster-Whisper, Wav2Vec2, Noisy-Whisper), the artifact-writing service and the
`stt` configuration section. It builds on `sa_core` and imports no other engine
and no host layer, so it can be used on its own with only numpy and soundfile
installed: every provider runtime (faster-whisper, torch, transformers) is
imported inside the constructor that needs it.
"""

from .base import STTResult, TranscriptSegment, TurkishSTTEngine
from .config import STTConfig
from .factory import create_transcription_service
from .service import TranscriptionService

__all__ = [
    "STTConfig",
    "STTResult",
    "TranscriptSegment",
    "TranscriptionService",
    "TurkishSTTEngine",
    "create_transcription_service",
]
