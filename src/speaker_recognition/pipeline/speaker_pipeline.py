import logging
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from time import perf_counter

import numpy as np

from speaker_recognition.audio import AudioPreprocessor, load_audio
from speaker_recognition.config.models import ApplicationConfig
from speaker_recognition.diarization.base import SpeakerDiarizer
from speaker_recognition.domain.models import (
    AudioStream,
    DiarizedSegment,
    ProcessingResult,
    SpeakerResult,
    SpeechSegment,
    StageTiming,
)
from speaker_recognition.embedding.base import SpeakerEmbedder
from speaker_recognition.embedding.windowing import embedding_windows
from speaker_recognition.exceptions import InvalidAudioError, NoSpeechDetectedError
from speaker_recognition.identification import SpeakerIdentifier, SpeakerVerifier
from speaker_recognition.persistence import SpeakerRepository
from speaker_recognition.utils.request_context import request_id_context
from speaker_recognition.vad.base import VoiceActivityDetector

logger = logging.getLogger("speaker_recognition.pipeline")


def _slice(stream: AudioStream, segment: SpeechSegment) -> np.ndarray:
    start = max(0, round(segment.start_seconds * stream.sample_rate))
    end = min(stream.samples.size, round(segment.end_seconds * stream.sample_rate))
    return stream.samples[start:end]


def _intersect_diarization(
    diarized: list[DiarizedSegment], speech: list[SpeechSegment]
) -> list[DiarizedSegment]:
    output: list[DiarizedSegment] = []
    for item in diarized:
        for active in speech:
            start = max(item.start_seconds, active.start_seconds)
            end = min(item.end_seconds, active.end_seconds)
            if end > start:
                output.append(DiarizedSegment(start, end, item.speaker_label))
    return output


def _resolve_overlaps(segments: list[DiarizedSegment]) -> list[DiarizedSegment]:
    """Resolve overlap deterministically using total surrounding duration then label."""
    if len(segments) < 2:
        return segments
    totals: dict[str, float] = defaultdict(float)
    for item in segments:
        totals[item.speaker_label] += item.duration_seconds
    boundaries = sorted({v for item in segments for v in (item.start_seconds, item.end_seconds)})
    atomic: list[DiarizedSegment] = []
    for start, end in pairwise(boundaries):
        active = [
            item.speaker_label
            for item in segments
            if item.start_seconds < end and item.end_seconds > start
        ]
        if active:
            label = sorted(set(active), key=lambda value: (-totals[value], value))[0]
            if atomic and atomic[-1].speaker_label == label and atomic[-1].end_seconds == start:
                previous = atomic.pop()
                atomic.append(DiarizedSegment(previous.start_seconds, end, label))
            else:
                atomic.append(DiarizedSegment(start, end, label))
    return atomic


class SpeakerPipeline:
    def __init__(
        self,
        config: ApplicationConfig,
        preprocessor: AudioPreprocessor,
        vad: VoiceActivityDetector,
        diarizer: SpeakerDiarizer,
        embedder: SpeakerEmbedder,
        identifier: SpeakerIdentifier,
        verifier: SpeakerVerifier,
        repository: SpeakerRepository,
    ):
        self.config = config
        self.preprocessor = preprocessor
        self.vad = vad
        self.diarizer = diarizer
        self.embedder = embedder
        self.identifier = identifier
        self.verifier = verifier
        self.repository = repository

    def _load(self, path: str | Path, timing: StageTiming):
        start = perf_counter()
        audio = load_audio(path)
        timing.audio_load_ms = (perf_counter() - start) * 1000
        start = perf_counter()
        audio = self.preprocessor.preprocess(audio, scope="inference")
        streams = self.preprocessor.streams(audio)
        timing.preprocessing_ms = (perf_counter() - start) * 1000
        return audio, streams

    def _segments(
        self,
        stream: AudioStream,
        allow_diarization: bool,
        timing: StageTiming,
        warnings: list[str] | None = None,
    ):
        start = perf_counter()
        detect_with_diagnostics = getattr(self.vad, "detect_with_diagnostics", None)
        if detect_with_diagnostics is None:
            speech = self.vad.detect(stream)
            diagnostics: dict[str, object] = {}
        else:
            detected = detect_with_diagnostics(stream)
            speech = detected.segments
            diagnostics = detected.diagnostics
        timing.vad_ms += (perf_counter() - start) * 1000
        if not speech:
            logger.warning(
                "vad_no_speech request_id=%s stream=%s diagnostics=%s",
                request_id_context.get(),
                stream.label,
                diagnostics,
            )
            raise NoSpeechDetectedError("No speech was detected", diagnostics)
        if allow_diarization and self.config.diarization.enabled:
            capped = (
                self.config.diarization.max_stream_seconds > 0
                and stream.duration_seconds > self.config.diarization.max_stream_seconds
            )
            if capped:
                message = (
                    f"Diarization skipped for stream '{stream.label}': "
                    f"{stream.duration_seconds:.1f}s exceeds diarization.max_stream_seconds "
                    f"({self.config.diarization.max_stream_seconds:.0f}s)"
                )
                logger.warning("diarization_cap %s", message)
                if warnings is not None:
                    warnings.append(message)
            else:
                start = perf_counter()
                diarized = self.diarizer.diarize(stream)
                timing.diarization_ms += (perf_counter() - start) * 1000
                diarized = (
                    _intersect_diarization(diarized, speech)
                    if self.config.vad.enabled
                    else diarized
                )
                if not self.config.diarization.overlap_detection:
                    diarized = _resolve_overlaps(diarized)
                return diarized
        return [
            DiarizedSegment(item.start_seconds, item.end_seconds, stream.label) for item in speech
        ]

    def _embed_group(
        self, stream: AudioStream, segments: list[DiarizedSegment], timing: StageTiming
    ):
        start = perf_counter()
        try:
            result = embedding_windows(
                stream,
                segments,
                self.embedder,
                window_seconds=self.config.embedding.window_seconds,
                hop_seconds=self.config.embedding.window_hop_seconds,
                max_windows=self.config.embedding.max_query_windows,
                min_segment_seconds=self.config.embedding.min_segment_seconds,
            )
        except ValueError as exc:
            raise NoSpeechDetectedError(
                "Speech was found, but no segment met embedding.min_segment_seconds"
            ) from exc
        timing.embedding_ms += (perf_counter() - start) * 1000
        if self.config.embedding.segment_aggregation == "centroid":
            result.weights = np.ones(result.windows.shape[0], dtype=np.float32)
        return result

    def process(self, path: str | Path, metric: str | None = None) -> ProcessingResult:
        total_start = perf_counter()
        timing = StageTiming()
        warnings: list[str] = []
        audio, streams = self._load(path, timing)
        results = []
        diarization_used = self.config.diarization.enabled and len(streams) == 1
        for stream in streams:
            segments = self._segments(stream, diarization_used, timing, warnings)
            groups: dict[str, list[DiarizedSegment]] = defaultdict(list)
            for item in segments:
                groups[item.speaker_label].append(item)
            for label, items in sorted(groups.items()):
                embedding = self._embed_group(stream, items, timing)
                result, search_ms, decision_ms = self.identifier.identify_timed(
                    embedding, label, list(items), metric
                )
                timing.search_ms += search_ms
                timing.decision_ms += decision_ms
                results.append(result)
        timing.total_ms = (perf_counter() - total_start) * 1000
        logger.info(
            "processing_complete request_id=%s file=%s audio_duration=%.3f provider=%s "
            "speakers=%d search_backend=%s total_ms=%.3f decisions=%s",
            request_id_context.get(),
            Path(path).name,
            audio.duration_seconds,
            self.embedder.model_key,
            len(results),
            self.config.search.backend,
            timing.total_ms,
            ",".join(item.decision for item in results),
        )
        return ProcessingResult(
            file=Path(path).name,
            sample_rate=audio.sample_rate,
            channel_mode=("split_channels" if len(streams) > 1 else "mono"),
            vad_enabled=self.config.vad.enabled,
            diarization_enabled=diarization_used,
            embedding_model=self.embedder.model_key,
            search_backend=self.config.search.backend,
            speakers=results,
            timing=timing,
            warnings=warnings,
        )

    def identify_metrics(self, path: str | Path, metrics: list[str]) -> list[SpeakerResult]:
        """Preprocess and embed once, then evaluate the same query with every metric."""
        timing = StageTiming()
        _, streams = self._load(path, timing)
        diarization_used = self.config.diarization.enabled and len(streams) == 1
        queries = []
        for stream in streams:
            segments = self._segments(stream, diarization_used, timing)
            groups: dict[str, list[DiarizedSegment]] = defaultdict(list)
            for item in segments:
                groups[item.speaker_label].append(item)
            for label, items in sorted(groups.items()):
                speech_segments: list[SpeechSegment] = list(items)
                queries.append((self._embed_group(stream, items, timing), label, speech_segments))
        if len(queries) != 1:
            raise InvalidAudioError(
                "Identify expects one speaker stream; use /v1/process for multi-speaker audio"
            )
        embedding, label, segments = queries[0]
        return [self.identifier.identify(embedding, label, segments, metric) for metric in metrics]

    def embed_file(self, path: str | Path) -> np.ndarray:
        return self.embed_query(path).centroid

    def embed_query(self, path: str | Path):
        timing = StageTiming()
        _, streams = self._load(path, timing)
        if len(streams) != 1:
            raise ValueError("Single embedding operations require one audio stream")
        segments = self._segments(streams[0], False, timing)
        return self._embed_group(streams[0], segments, timing)

    def verify(self, path: str | Path, speaker_id: str, metric: str | None = None):
        embedding = self.embed_query(path)
        profile = self.repository.get_profile(speaker_id, self.embedder.model_key)
        references = self.repository.list_references(
            self.embedder.model_key, speaker_id, active_only=True
        )
        return self.verifier.verify(speaker_id, embedding, profile, references, metric)

    def diarize(self, path: str | Path) -> list[DiarizedSegment]:
        timing = StageTiming()
        _, streams = self._load(path, timing)
        if len(streams) > 1:
            return [
                DiarizedSegment(0.0, stream.duration_seconds, stream.label) for stream in streams
            ]
        return self._segments(streams[0], True, timing)
