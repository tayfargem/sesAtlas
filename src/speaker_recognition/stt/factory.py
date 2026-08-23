from speaker_recognition.config.models import STTConfig
from speaker_recognition.exceptions import ModelUnavailableError

from .base import TurkishSTTEngine
from .engines import (
    FasterWhisperTurkishEngine,
    NoisyWhisperTurkishEngine,
    Wav2VecTurkishEngine,
)
from .service import TranscriptionService


def create_transcription_service(config: STTConfig) -> TranscriptionService:
    if not config.enabled:
        raise ModelUnavailableError("Speech-to-text is disabled by configuration")
    engine: TurkishSTTEngine
    if config.provider == "faster_whisper":
        engine = FasterWhisperTurkishEngine(config.model, config.device, config.compute_type)
    elif config.provider == "wav2vec2":
        engine = Wav2VecTurkishEngine(config.model, config.device, config.compute_type)
    else:
        engine = NoisyWhisperTurkishEngine(config.model, config.device, config.compute_type)
    return TranscriptionService(engine, config.output_directory)
