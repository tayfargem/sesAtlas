"""Emotion result types for the speech-emotion engine."""

from dataclasses import dataclass, field


@dataclass(slots=True)
class EmotionSummary:
    dominant_emotion: str
    dominant_emotion_score: float
    emotion_scores: dict[str, float]
    dominant_sentiment: str
    sentiment_scores: dict[str, float]


@dataclass(slots=True)
class EmotionWindowResult:
    start_seconds: float
    end_seconds: float
    speech_duration_seconds: float
    status: str
    summary: EmotionSummary | None = None


@dataclass(slots=True)
class EmotionTrackResult:
    speaker_label: str
    source_channel: int | None
    summary: EmotionSummary | None
    windows: list[EmotionWindowResult] = field(default_factory=list)
    peak_emotion: str | None = None
    peak_emotion_score: float = 0.0


@dataclass(slots=True)
class EmotionAnalysisResult:
    file: str
    sample_rate: int
    channel_mode: str
    emotion_model: str
    window_seconds: float
    hop_seconds: float
    tracks: list[EmotionTrackResult]
    inference_ms: float
