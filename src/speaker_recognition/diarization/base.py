from abc import ABC, abstractmethod

from speaker_recognition.domain.models import AudioStream, DiarizedSegment


class SpeakerDiarizer(ABC):
    def warm_up(self) -> None:
        """Validate optional runtime resources before the first request."""
        return None

    @abstractmethod
    def diarize(self, audio: AudioStream) -> list[DiarizedSegment]:
        pass
