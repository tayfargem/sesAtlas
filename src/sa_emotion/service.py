from collections import defaultdict
from pathlib import Path
from time import perf_counter
from typing import Literal

import numpy as np

from sa_core.audio import AudioPreprocessor, load_audio
from sa_core.diarization.base import SpeakerDiarizer
from sa_core.types import AudioStream, SpeechSegment
from sa_core.vad.base import VoiceActivityDetector

from .base import EMOTION_LABELS, EmotionAnalyzer
from .config import EmotionConfig
from .types import (
    EmotionAnalysisResult,
    EmotionSummary,
    EmotionTrackResult,
    EmotionWindowResult,
)

SENTIMENT_GROUPS = {
    "positive": ("happy",),
    "negative": ("angry", "disgusted", "fearful", "sad"),
    "neutral": ("neutral",),
    "uncertain": ("surprised", "other", "unknown"),
}


def summarize_scores(scores: dict[str, float]) -> EmotionSummary:
    normalized = {label: float(scores.get(label, 0.0)) for label in EMOTION_LABELS}
    total = sum(normalized.values())
    if total > 0:
        normalized = {label: value / total for label, value in normalized.items()}
        dominant_emotion = max(normalized, key=normalized.__getitem__)
    else:
        normalized = {label: 0.0 for label in EMOTION_LABELS}
        dominant_emotion = "unknown"
    sentiment = {
        name: float(sum(normalized[label] for label in labels))
        for name, labels in SENTIMENT_GROUPS.items()
    }
    dominant_sentiment = max(sentiment, key=sentiment.__getitem__) if total > 0 else "uncertain"
    return EmotionSummary(
        dominant_emotion=dominant_emotion,
        dominant_emotion_score=normalized[dominant_emotion],
        emotion_scores=normalized,
        dominant_sentiment=dominant_sentiment,
        sentiment_scores=sentiment,
    )


def window_bounds(duration: float, window: float, hop: float) -> list[tuple[float, float]]:
    if duration <= 0:
        return []
    if duration <= window:
        return [(0.0, duration)]
    starts: list[float] = []
    start = 0.0
    while start + window <= duration:
        starts.append(start)
        start += hop
    final_start = max(0.0, duration - window)
    if not starts or abs(starts[-1] - final_start) > 1e-6:
        starts.append(final_start)
    return [(value, min(duration, value + window)) for value in starts]


def _intersections(segments: list[SpeechSegment], start: float, end: float) -> list[SpeechSegment]:
    output = []
    for segment in segments:
        left = max(start, segment.start_seconds)
        right = min(end, segment.end_seconds)
        if right > left:
            output.append(SpeechSegment(left, right))
    return output


def _waveform(stream: AudioStream, segments: list[SpeechSegment]) -> np.ndarray:
    chunks = []
    for segment in segments:
        start = max(0, round(segment.start_seconds * stream.sample_rate))
        end = min(stream.samples.size, round(segment.end_seconds * stream.sample_rate))
        if end > start:
            chunks.append(stream.samples[start:end])
    return (
        np.concatenate(chunks).astype(np.float32, copy=False) if chunks else np.empty(0, np.float32)
    )


class EmotionAnalysisService:
    """Window-based emotion analysis over one audio file.

    ``vad`` and ``diarizer`` are optional injected collaborators, typed against
    the `sa_core` interfaces only. With neither supplied, each channel is
    treated as one fully active track; supplying a VAD narrows a track to its
    speech segments, and a diarizer plus ``diarization_enabled`` splits a mono
    track per detected speaker. Constructing concrete backends is the host
    layer's responsibility.
    """

    def __init__(
        self,
        config: EmotionConfig,
        preprocessor: AudioPreprocessor,
        analyzer: EmotionAnalyzer,
        *,
        vad: VoiceActivityDetector | None = None,
        diarizer: SpeakerDiarizer | None = None,
        diarization_enabled: bool = False,
    ):
        self.config = config
        self.preprocessor = preprocessor
        self.vad = vad
        self.diarizer = diarizer
        self.analyzer = analyzer
        self.diarization_enabled = diarization_enabled

    @property
    def model_key(self) -> str:
        return self.analyzer.model_key

    def _tracks(
        self, streams: list[AudioStream]
    ) -> list[tuple[AudioStream, str, list[SpeechSegment]]]:
        tracks: list[tuple[AudioStream, str, list[SpeechSegment]]] = []
        for stream in streams:
            if self.vad is None:
                tracks.append((stream, stream.label, [SpeechSegment(0.0, stream.duration_seconds)]))
                continue
            speech = self.vad.detect(stream)
            diarizer = self.diarizer if self.diarization_enabled else None
            if diarizer is not None and len(streams) == 1 and speech:
                grouped: dict[str, list[SpeechSegment]] = defaultdict(list)
                for item in diarizer.diarize(stream):
                    for active in speech:
                        start = max(item.start_seconds, active.start_seconds)
                        end = min(item.end_seconds, active.end_seconds)
                        if end > start:
                            grouped[item.speaker_label].append(SpeechSegment(start, end))
                tracks.extend((stream, label, items) for label, items in sorted(grouped.items()))
            else:
                tracks.append((stream, stream.label, speech))
        return tracks

    def analyze_audio(
        self,
        path: str | Path,
        *,
        channel_mode: Literal["auto", "mono", "split_channels"] | None = None,
    ) -> EmotionAnalysisResult:
        started = perf_counter()
        preprocessor = self.preprocessor
        if channel_mode is not None:
            preprocessor = AudioPreprocessor(
                self.preprocessor.config.model_copy(update={"channel_mode": channel_mode})
            )
        audio = preprocessor.preprocess(
            load_audio(path),
            scope="inference",
        )
        streams = preprocessor.streams(audio)
        tracks = []
        for stream, label, speech in self._tracks(streams):
            windows = []
            weighted = dict.fromkeys(EMOTION_LABELS, 0.0)
            total_speech = 0.0
            for start, end in window_bounds(
                stream.duration_seconds,
                self.config.window_seconds,
                self.config.hop_seconds,
            ):
                active = _intersections(speech, start, end)
                speech_seconds = sum(item.duration_seconds for item in active)
                if speech_seconds < self.config.min_speech_seconds:
                    windows.append(
                        EmotionWindowResult(start, end, speech_seconds, "insufficient_speech")
                    )
                    continue
                scores = self.analyzer.predict(_waveform(stream, active), stream.sample_rate)
                summary = summarize_scores(scores)
                windows.append(EmotionWindowResult(start, end, speech_seconds, "analyzed", summary))
                for emotion, score in summary.emotion_scores.items():
                    weighted[emotion] += score * speech_seconds
                total_speech += speech_seconds
            aggregate = (
                summarize_scores(
                    {label_: score / total_speech for label_, score in weighted.items()}
                )
                if total_speech
                else None
            )
            tracks.append(EmotionTrackResult(label, stream.source_channel, aggregate, windows))
        return EmotionAnalysisResult(
            file=Path(path).name,
            sample_rate=audio.sample_rate,
            channel_mode="split_channels" if len(streams) > 1 else "mono",
            emotion_model=self.model_key,
            window_seconds=self.config.window_seconds,
            hop_seconds=self.config.hop_seconds,
            tracks=tracks,
            inference_ms=(perf_counter() - started) * 1000,
        )
