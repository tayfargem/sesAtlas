from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class TranscriptSegment:
    start_seconds: float
    end_seconds: float
    text: str
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class STTResult:
    text: str
    segments: list[TranscriptSegment] = field(default_factory=list)
    language: str = "tr"
    processing_time_seconds: float = 0.0
    model_name: str = ""


class TurkishSTTEngine(ABC):
    @abstractmethod
    def transcribe(self, audio: str | Path, *, return_timestamps: bool = True) -> STTResult:
        pass

    @property
    def supports_streaming(self) -> bool:
        return False
