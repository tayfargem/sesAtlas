from sa_core.config.models import VadConfig
from sa_core.types import AudioStream, SpeechSegment

from .base import VoiceActivityDetector


class PassThroughVad(VoiceActivityDetector):
    def detect(self, audio: AudioStream) -> list[SpeechSegment]:
        return [SpeechSegment(0.0, audio.duration_seconds)]


def create_vad(config: VadConfig, *, device: str = "cpu") -> VoiceActivityDetector:
    if not config.enabled or config.provider == "fake":
        return PassThroughVad()
    if config.provider == "firered":
        from .firered_vad import FireRedVoiceActivityDetector

        return FireRedVoiceActivityDetector(config, device=device)
    if config.provider == "silero":
        from .silero_vad import SileroVoiceActivityDetector

        return SileroVoiceActivityDetector(config, device=device)
    if config.provider == "ten":
        from .ten_vad import TenVadVoiceActivityDetector

        return TenVadVoiceActivityDetector(config, device=device)
    # pyannote / webrtc are listed in vad.provider so the full option set is visible,
    # but their runtimes are not wired up yet: hand back a placeholder that refuses at
    # warm-up rather than importing a heavy dependency or silently using another model.
    from .placeholders import PlaceholderVoiceActivityDetector

    return PlaceholderVoiceActivityDetector(config.provider)


__all__ = ["PassThroughVad", "VoiceActivityDetector", "create_vad"]
