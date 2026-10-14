from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class SynthesisResult:
    """One synthesized utterance, described well enough to audit it later."""

    text: str
    normalized_text: str
    model_name: str
    model_revision: str
    variant: str
    sample_rate: int
    duration_seconds: float
    processing_time_seconds: float
    seed: int
    steps: int
    cfg: float
    speed: float
    channels: int = 1
    synthetic: bool = True


class TurkishTTSEngine(ABC):
    @abstractmethod
    def synthesize(self, text: str, destination: Path) -> SynthesisResult:
        """Write one WAV to ``destination`` and describe what was produced."""

    @property
    def supports_streaming(self) -> bool:
        return False
