from collections import defaultdict
from pathlib import Path
from time import perf_counter
from typing import Literal

import numpy as np

from sa_core.audio import AudioPreprocessor, load_audio, slice_samples
from sa_core.diarization.base import SpeakerDiarizer
from sa_core.diarization.postprocess import intersect_diarization
from sa_core.types import AudioData, AudioStream, SpeechSegment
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


def summarize_scores(
    scores: dict[str, float],
    confidence_threshold: float = 0.0,
) -> EmotionSummary:
    normalized = {label: float(scores.get(label, 0.0)) for label in EMOTION_LABELS}
    total = sum(normalized.values())
    if total > 0:
        normalized = {label: value / total for label, value in normalized.items()}
        values = list(normalized.values())
        if max(values) - min(values) < 1e-6:
            dominant_emotion = "unknown"
        else:
            cand_emotion = max(normalized, key=normalized.__getitem__)
            if confidence_threshold > 0.0 and normalized[cand_emotion] < confidence_threshold:
                dominant_emotion = "unknown"
            else:
                dominant_emotion = cand_emotion
    else:
        normalized = {label: 0.0 for label in EMOTION_LABELS}
        dominant_emotion = "unknown"
    sentiment = {
        name: float(sum(normalized[label] for label in labels))
        for name, labels in SENTIMENT_GROUPS.items()
    }
    if total > 0:
        values = list(normalized.values())
        if max(values) - min(values) < 1e-6:
            dominant_sentiment = "uncertain"
        else:
            cand_sentiment = max(sentiment, key=sentiment.__getitem__)
            if confidence_threshold > 0.0 and sentiment[cand_sentiment] < confidence_threshold:
                dominant_sentiment = "uncertain"
            else:
                dominant_sentiment = cand_sentiment
    else:
        dominant_sentiment = "uncertain"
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
    chunks: list[np.ndarray] = []
    for segment in segments:
        waveform = slice_samples(stream, segment.start_seconds, segment.end_seconds)
        if waveform.size:
            chunks.append(waveform)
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
                for item in intersect_diarization(diarizer.diarize(stream), speech):
                    grouped[item.speaker_label].append(item)
                tracks.extend((stream, label, items) for label, items in sorted(grouped.items()))
            else:
                tracks.append((stream, stream.label, speech))
        return tracks

    def analyze_audio(
        self,
        path: str | Path | AudioData,
        *,
        channel_mode: Literal["auto", "mono", "split_channels"] | None = None,
        precomputed_tracks: list[tuple[AudioStream, str, list[SpeechSegment]]] | None = None,
        sample_rate: int | None = None,
    ) -> EmotionAnalysisResult:
        started = perf_counter()
        if precomputed_tracks is not None:
            resolved_sample_rate = (
                sample_rate
                if sample_rate is not None
                else (precomputed_tracks[0][0].sample_rate if precomputed_tracks else 16000)
            )
            raw_tracks = precomputed_tracks
            channels = (
                len(
                    {
                        stream.source_channel
                        for stream, _, _ in raw_tracks
                        if stream.source_channel is not None
                    }
                )
                or 1
            )
            resolved_channel_mode = "split_channels" if channels > 1 else "mono"
            file_name = (
                path.source.name
                if isinstance(path, AudioData) and path.source
                else ("live_window.wav" if isinstance(path, AudioData) else Path(path).name)
            )
        else:
            preprocessor = self.preprocessor
            if channel_mode is not None:
                preprocessor = AudioPreprocessor(
                    self.preprocessor.config.model_copy(update={"channel_mode": channel_mode})
                )
            if isinstance(path, AudioData):
                raw_audio = path
                file_name = path.source.name if path.source else "live_window.wav"
            else:
                raw_audio = load_audio(path)
                file_name = Path(path).name
            audio = preprocessor.preprocess(
                raw_audio,
                scope="inference",
            )
            streams = preprocessor.streams(audio)
            raw_tracks = self._tracks(streams)
            resolved_sample_rate = audio.sample_rate
            resolved_channel_mode = "split_channels" if len(streams) > 1 else "mono"
        tracks = []
        for stream, label, speech in raw_tracks:
            windows: list[EmotionWindowResult] = []
            weighted = dict.fromkeys(EMOTION_LABELS, 0.0)
            total_speech = 0.0
            pending_specs: list[tuple[float, float, float, np.ndarray | None]] = []
            active_waveforms: list[np.ndarray] = []
            for start, end in window_bounds(
                stream.duration_seconds,
                self.config.window_seconds,
                self.config.hop_seconds,
            ):
                active = _intersections(speech, start, end)
                speech_seconds = sum(item.duration_seconds for item in active)
                if speech_seconds < self.config.min_speech_seconds:
                    pending_specs.append((start, end, speech_seconds, None))
                else:
                    wf = _waveform(stream, active)
                    pending_specs.append((start, end, speech_seconds, wf))
                    active_waveforms.append(wf)
            batch_scores = (
                self.analyzer.predict_batch(active_waveforms, stream.sample_rate)
                if len(active_waveforms) > 1
                else (
                    [self.analyzer.predict(active_waveforms[0], stream.sample_rate)]
                    if active_waveforms
                    else []
                )
            )
            score_iter = iter(batch_scores)
            peak_emotion: str | None = None
            peak_emotion_score: float = 0.0
            for start, end, speech_seconds, window_wf in pending_specs:
                if window_wf is None:
                    windows.append(
                        EmotionWindowResult(start, end, speech_seconds, "insufficient_speech")
                    )
                    continue
                scores = next(score_iter)
                summary = summarize_scores(scores, self.config.confidence_threshold)
                windows.append(EmotionWindowResult(start, end, speech_seconds, "analyzed", summary))
                for emotion, score in summary.emotion_scores.items():
                    weighted[emotion] += score * speech_seconds
                total_speech += speech_seconds
                if (
                    summary.dominant_emotion != "unknown"
                    and summary.dominant_emotion_score > peak_emotion_score
                ):
                    peak_emotion = summary.dominant_emotion
                    peak_emotion_score = summary.dominant_emotion_score
            aggregate = (
                summarize_scores(
                    {label_: score / total_speech for label_, score in weighted.items()},
                    self.config.confidence_threshold,
                )
                if total_speech
                else None
            )
            tracks.append(
                EmotionTrackResult(
                    label,
                    stream.source_channel,
                    aggregate,
                    windows,
                    peak_emotion=peak_emotion,
                    peak_emotion_score=peak_emotion_score,
                )
            )
        return EmotionAnalysisResult(
            file=file_name,
            sample_rate=resolved_sample_rate,
            channel_mode=resolved_channel_mode,
            emotion_model=self.model_key,
            window_seconds=self.config.window_seconds,
            hop_seconds=self.config.hop_seconds,
            tracks=tracks,
            inference_ms=(perf_counter() - started) * 1000,
        )
