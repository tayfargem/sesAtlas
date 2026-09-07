from abc import ABC, abstractmethod

from speaker_recognition.domain.models import AudioStream, SpeechSegment, VadDetectionResult


class VoiceActivityDetector(ABC):
    def warm_up(self) -> None:
        """Prepare optional runtime resources before the first request."""
        return None

    @abstractmethod
    def detect(self, audio: AudioStream) -> list[SpeechSegment]:
        pass

    def detect_with_diagnostics(self, audio: AudioStream) -> VadDetectionResult:
        return VadDetectionResult(self.detect(audio))
