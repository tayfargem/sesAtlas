from abc import ABC, abstractmethod

from speaker_recognition.domain.models import AudioStream, DiarizedSegment


class SpeakerDiarizer(ABC):
    @abstractmethod
    def diarize(self, audio: AudioStream) -> list[DiarizedSegment]:
        pass
