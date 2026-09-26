"""Audio, segment and timing dataclasses shared by every voice engine.

These types describe signal in and stage measurements out; they are not
tied to speaker identity or emotion. Speaker-specific results live in
`sa_speaker.types` and emotion results in `sa_emotion.types`; both import the
dataclasses defined here.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np


@dataclass(slots=True)
class AudioData:
    samples: np.ndarray
    sample_rate: int
    source: Path | None = None

    @property
    def channels(self) -> int:
        return int(self.samples.shape[0])

    @property
    def duration_seconds(self) -> float:
        return float(self.samples.shape[1] / self.sample_rate)


@dataclass(slots=True)
class AudioStream:
    label: str
    samples: np.ndarray
    sample_rate: int
    source_channel: int | None = None

    @property
    def duration_seconds(self) -> float:
        return float(self.samples.size / self.sample_rate)


@dataclass(slots=True, frozen=True)
class SpeechSegment:
    start_seconds: float
    end_seconds: float

    @property
    def duration_seconds(self) -> float:
        return self.end_seconds - self.start_seconds


@dataclass(slots=True, frozen=True)
class VadDetectionResult:
    segments: list[SpeechSegment]
    diagnostics: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True, frozen=True)
class DiarizedSegment(SpeechSegment):
    speaker_label: str


@dataclass(slots=True)
class StageTiming:
    audio_load_ms: float = 0.0
    preprocessing_ms: float = 0.0
    vad_ms: float = 0.0
    diarization_ms: float = 0.0
    embedding_ms: float = 0.0
    search_ms: float = 0.0
    decision_ms: float = 0.0
    total_ms: float = 0.0
