from abc import ABC, abstractmethod

from speaker_recognition.domain.models import AudioStream, SpeechSegment


class VoiceActivityDetector(ABC):
    @abstractmethod
    def detect(self, audio: AudioStream) -> list[SpeechSegment]:
        pass
