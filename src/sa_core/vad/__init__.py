from sa_core.config.models import VadConfig
from sa_core.types import AudioStream, SpeechSegment

from .base import VoiceActivityDetector


class PassThroughVad(VoiceActivityDetector):
    def detect(self, audio: AudioStream) -> list[SpeechSegment]:
        return [SpeechSegment(0.0, audio.duration_seconds)]


def create_vad(config: VadConfig, *, device: str = "cpu") -> VoiceActivityDetector:
    if not config.enabled or config.provider == "fake":
        return PassThroughVad()
    from .silero_vad import SileroVoiceActivityDetector

    return SileroVoiceActivityDetector(config, device=device)


__all__ = ["PassThroughVad", "VoiceActivityDetector", "create_vad"]
