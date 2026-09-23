from speaker_recognition.config.models import VadConfig
from speaker_recognition.domain.models import AudioStream, SpeechSegment

from .base import VoiceActivityDetector


class PassThroughVad(VoiceActivityDetector):
    def detect(self, audio: AudioStream) -> list[SpeechSegment]:
        return [SpeechSegment(0.0, audio.duration_seconds)]


def create_vad(config: VadConfig) -> VoiceActivityDetector:
    if not config.enabled or config.provider == "fake":
        return PassThroughVad()
    from .silero_vad import SileroVoiceActivityDetector

    return SileroVoiceActivityDetector(config)


__all__ = ["PassThroughVad", "VoiceActivityDetector", "create_vad"]
