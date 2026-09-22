import logging
import shutil
from collections.abc import Iterator, Sequence
from hashlib import sha256
from pathlib import Path
from typing import Any

import numpy as np

from speaker_recognition.audio import AudioPreprocessor, load_audio
from speaker_recognition.config.fingerprint import compute_fingerprint, extract_extraction_config
from speaker_recognition.config.models import ApplicationConfig, EmbeddingConfig, EnrollmentConfig
from speaker_recognition.domain.models import AudioStream, EnrollmentResult, SpeechSegment
from speaker_recognition.embedding.base import SpeakerEmbedder
from speaker_recognition.embedding.windowing import embedding_windows
from speaker_recognition.exceptions import (
    AudioSkippedError,
    EnrollmentValidationError,
    InvalidAudioError,
)
from speaker_recognition.persistence import SpeakerRepository
from speaker_recognition.search.base import SpeakerSearchBackend
from speaker_recognition.vad.base import VoiceActivityDetector

from .aggregation import aggregate_embeddings
from .sub_centers import generate_sub_centers

logger = logging.getLogger("speaker_recognition.enrollment")


def ensure_profile_sub_centers(
    repository: SpeakerRepository,
    model_key: str,
    *,
    max_sub_centers: int,
    split_threshold: float,
) -> None:
    """Regenerate persisted sub-centers for every active profile.

    Speakers with too few or too similar references fall back to a single
    centroid via ``generate_sub_centers``, keeping search deterministic.
    Unchanged speakers are no-ops that do not bump the catalog revision.
    """
    profiles = repository.list_profiles(model_key)
    if not profiles:
        return
    for profile in profiles:
        references = repository.list_references(model_key, profile.speaker_id)
        if not references:
            continue
        sub_centers = generate_sub_centers(
            [item.embedding for item in references],
            [item.speech_duration_seconds for item in references],
            max_sub_centers=max_sub_centers,
            split_threshold=split_threshold,
        )
        repository.upsert_sub_centers(profile.speaker_id, model_key, sub_centers)


class EnrollmentService:
    def __init__(
        self,
        config: EnrollmentConfig,
        preprocessor: AudioPreprocessor,
        vad: VoiceActivityDetector,
        embedder: SpeakerEmbedder,
        repository: SpeakerRepository,
        search: SpeakerSearchBackend,
        audio_store: Path,
        embedding_config: EmbeddingConfig | None = None,
        app_config: ApplicationConfig | None = None,
    ):
        self.config = config
        self.embedding_config = embedding_config or EmbeddingConfig(provider="fake")
        self.preprocessor = preprocessor
        self.vad = vad
        self.embedder = embedder
        self.repository = repository
        self.search = search
        self.audio_store = audio_store
        self.extraction_config = extract_extraction_config(app_config) if app_config else {}
        self.config_fingerprint = compute_fingerprint(self.extraction_config)

    def _stream(self, audio, channel_index: int | None) -> AudioStream:
        if channel_index is not None:
            if channel_index < 0 or channel_index >= audio.channels:
                raise EnrollmentValidationError(
                    f"channel_index {channel_index} is invalid for {audio.channels}-channel audio"
                )
            return AudioStream(
                f"CHANNEL_{channel_index}",
                np.ascontiguousarray(audio.samples[channel_index], dtype=np.float32),
                audio.sample_rate,
                channel_index,
            )
        streams = self.preprocessor.streams(audio)
        if len(streams) == 1:
            return streams[0]
        mono = np.ascontiguousarray(np.mean(audio.samples, axis=0, dtype=np.float32))
        return AudioStream("SPEAKER_00", mono, audio.sample_rate)

    def _iter_enrollment_samples(
        self,
        files: Sequence[str | Path],
        channel_indexes: Sequence[int | None] | None,
        recording_ids: Sequence[str | None] | None,
    ) -> Iterator[dict[str, Any]]:
        """Yield enrollment samples (stream + vad segments) for ``files``.

        A single file (or when spread sampling is disabled) yields one sample per file.
        For multiple files with ``spread_sampling`` enabled, speech is drawn round-robin
        from fixed windows of every file (e.g. the first 30s of each call, then the next
        30s, ...) so a speaker aggregated from many recordings receives a few-shot sample
        from as many of them as possible instead of only the earliest ones. The caller
        stops once the total-speech budget is reached and may truncate the final sample.
        """
        spread = self.config.spread_sampling and len(files) > 1
        cache: dict[Path, tuple[AudioStream | None, list[SpeechSegment]]] = {}

        def load(
            path: Path, channel_index: int | None
        ) -> tuple[AudioStream | None, list[SpeechSegment], dict[str, Any] | None]:
            cached = cache.get(path)
            if cached is not None:
                return cached[0], cached[1], None
            try:
                audio = self.preprocessor.preprocess(
                    load_audio(path),
                    scope="enrollment",
                )
            except (AudioSkippedError, InvalidAudioError) as exc:
                cache[path] = (None, [])
                skip: dict[str, Any] = {
                    "code": exc.code if isinstance(exc, AudioSkippedError) else "INVALID_AUDIO",
                    "reason": str(exc),
                }
                return None, [], skip
            stream = self._stream(audio, channel_index)
            segments = self.vad.detect(stream)
            cache[path] = (stream, segments)
            return stream, segments, None

        if not spread:
            for index, path_like in enumerate(files):
                path = Path(path_like)
                channel_index = channel_indexes[index] if channel_indexes is not None else None
                recording_id = recording_ids[index] if recording_ids is not None else None
                stream, segments, skip = load(path, channel_index)
                if skip is not None:
                    yield {
                        "skipped": True,
                        "path": path,
                        "code": skip["code"],
                        "reason": skip["reason"],
                        "channel_index": channel_index,
                        "recording_id": recording_id,
                    }
                    continue
                if stream is None:
                    continue
                yield {
                    "path": path,
                    "stream": stream,
                    "segments": segments,
                    "speech_seconds": sum(item.duration_seconds for item in segments),
                    "channel_index": channel_index,
                    "recording_id": recording_id,
                }
            return

        window_seconds = self.config.spread_window_seconds
        per_file_seconds = self.config.spread_per_file_seconds
        pairs = [
            (
                Path(item),
                channel_indexes[i] if channel_indexes is not None else None,
                recording_ids[i] if recording_ids is not None else None,
            )
            for i, item in enumerate(files)
        ]
        reported_skips: set[Path] = set()
        window = 0
        while True:
            progress = False
            for path, channel_index, recording_id in pairs:
                stream, segments, skip = load(path, channel_index)
                if skip is not None:
                    if path not in reported_skips:
                        reported_skips.add(path)
                        yield {
                            "skipped": True,
                            "path": path,
                            "code": skip["code"],
                            "reason": skip["reason"],
                            "channel_index": channel_index,
                            "recording_id": recording_id,
                        }
                    continue
                if stream is None:
                    continue
                w0 = window * window_seconds
                if w0 >= stream.duration_seconds:
                    continue
                w1 = min(w0 + window_seconds, stream.duration_seconds)
                selected: list[SpeechSegment] = []
                used = 0.0
                for seg in segments:
                    start = max(seg.start_seconds, w0)
                    end = min(seg.end_seconds, w1)
                    if end <= start:
                        continue
                    duration = end - start
                    if used + duration > per_file_seconds:
                        end = start + (per_file_seconds - used)
                        duration = per_file_seconds - used
                        selected.append(SpeechSegment(start - w0, end - w0))
                        used = per_file_seconds
                        break
                    selected.append(SpeechSegment(start - w0, end - w0))
                    used += duration
                    if used >= per_file_seconds - 1e-9:
                        break
                if not selected:
                    continue
                limit0 = int(w0 * stream.sample_rate)
                limit1 = int(w1 * stream.sample_rate)
                window_stream = AudioStream(
                    stream.label,
                    stream.samples[limit0:limit1],
                    stream.sample_rate,
                    stream.source_channel,
                )
                progress = True
                yield {
                    "path": path,
                    "stream": window_stream,
                    "segments": selected,
                    "speech_seconds": sum(item.duration_seconds for item in selected),
                    "channel_index": channel_index,
                    "recording_id": recording_id,
                }
            if not progress:
                break
            window += 1

    def _quality(self, stream: AudioStream, speech_seconds: float) -> tuple[float, float, float]:
        activity_ratio = min(1.0, speech_seconds / max(stream.duration_seconds, 1e-6))
        clipping_ratio = float(np.mean(np.abs(stream.samples) >= 0.999))
        duration_score = min(1.0, speech_seconds / self.config.duration_saturation_seconds)
        clipping_score = 1.0 - min(1.0, clipping_ratio / max(self.config.max_clipping_ratio, 1e-6))
        activity_score = min(1.0, activity_ratio / self.config.activity_saturation_ratio)
        quality = 0.50 * duration_score + 0.30 * clipping_score + 0.20 * activity_score
        return float(quality), activity_ratio, clipping_ratio

    def rebuild_search_index(self) -> None:
        if self.config.aggregation == "sub_center":
            ensure_profile_sub_centers(
                self.repository,
                self.embedder.model_key,
                max_sub_centers=self.config.max_sub_centers,
                split_threshold=self.config.sub_center_split_threshold,
            )
        profiles = self.repository.list_profiles(self.embedder.model_key)
        references = self.repository.list_references(self.embedder.model_key)
        self.search.rebuild(profiles, self.repository.catalog_revision, references or None)

    def remove_reference(self, speaker_id: str, reference_internal_id: int) -> dict:
        """Delete one reference, re-select the active set and refresh the centroid profile."""
        model_key = self.embedder.model_key
        remaining = self.repository.list_references(model_key, speaker_id, active_only=False)
        deletable = [item for item in remaining if item.internal_id != int(reference_internal_id)]
        if not deletable:
            raise EnrollmentValidationError(
                "Cannot delete the last remaining reference of a speaker"
            )
        self.repository.delete_reference(speaker_id, model_key, int(reference_internal_id))
        profile = self.repository.select_active_references(
            speaker_id,
            model_key,
            limit=self.config.max_active_references,
            quality_weight=self.config.quality_selection_weight,
            diversity_weight=self.config.diversity_selection_weight,
        )
        self.rebuild_search_index()
        return {
            "speakerId": speaker_id,
            "modelKey": model_key,
            "referenceCount": profile.reference_count,
        }

    def enroll(
        self,
        speaker_id: str,
        files: Sequence[str | Path],
        display_name: str | None = None,
        *,
        channel_indexes: Sequence[int | None] | None = None,
        recording_ids: Sequence[str | None] | None = None,
        rebuild_index: bool = True,
    ) -> EnrollmentResult:
        if not files:
            raise EnrollmentValidationError("Enrollment requires at least one audio file")
        if channel_indexes is not None and len(channel_indexes) != len(files):
            raise EnrollmentValidationError("channel_indexes must match enrollment files")
        if recording_ids is not None and len(recording_ids) != len(files):
            raise EnrollmentValidationError("recording_ids must match enrollment files")

        processed: list[dict] = []
        total_speech_seconds = 0.0
        effective_minimum = min(
            self.config.min_reference_speech_seconds,
            self.config.min_total_speech_seconds / len(files),
        )
        warnings: list[str] = []
        for sample in self._iter_enrollment_samples(files, channel_indexes, recording_ids):
            path = sample["path"]
            if sample.get("skipped"):
                warnings.append(f"{path.name}: {sample['reason']}")
                logger.warning(
                    "enrollment_skip speaker=%s file=%s code=%s reason=%s",
                    speaker_id,
                    path.name,
                    sample.get("code", "SKIPPED"),
                    sample["reason"],
                )
                continue
            remaining = self.config.max_total_speech_seconds - total_speech_seconds
            if remaining <= 0:
                break
            stream = sample["stream"]
            segments = sample["segments"]
            speech_seconds = sample["speech_seconds"]
            channel_index = sample["channel_index"]
            recording_id = sample["recording_id"]
            truncated = False
            if total_speech_seconds + speech_seconds > self.config.max_total_speech_seconds:
                # Use only the first `remaining` seconds so a speaker with far more
                # audio than the cap (e.g. a GSM side aggregated across long calls)
                # still enrolls instead of failing.
                limit_frames = int(remaining * stream.sample_rate)
                if limit_frames <= 0:
                    break
                stream = AudioStream(
                    stream.label,
                    stream.samples[:limit_frames],
                    stream.sample_rate,
                    stream.source_channel,
                )
                segments = self.vad.detect(stream)
                speech_seconds = sum(item.duration_seconds for item in segments)
                truncated = True
            quality, activity_ratio, clipping_ratio = self._quality(stream, speech_seconds)
            if speech_seconds < effective_minimum:
                warnings.append(
                    f"{path.name}: {speech_seconds:.3f}s speech is below the "
                    f"{effective_minimum:.3f}s per-record minimum — skipped"
                )
                logger.warning(
                    "enrollment_skip speaker=%s file=%s reason=below_minimum "
                    "speech_seconds=%.3f effective_minimum=%.3f truncated=%s",
                    speaker_id,
                    path.name,
                    speech_seconds,
                    effective_minimum,
                    truncated,
                )
                if truncated:
                    break
                continue
            if (
                isinstance(self.repository, SpeakerRepository)
                and clipping_ratio > self.config.max_clipping_ratio
            ):
                warnings.append(
                    f"{path.name}: clipping ratio {clipping_ratio:.4f} exceeds "
                    f"{self.config.max_clipping_ratio:.4f} — skipped"
                )
                logger.warning(
                    "enrollment_skip speaker=%s file=%s reason=clipping_ratio=%.4f",
                    speaker_id,
                    path.name,
                    clipping_ratio,
                )
                if truncated:
                    break
                continue
            try:
                query = embedding_windows(
                    stream,
                    segments,
                    self.embedder,
                    window_seconds=self.embedding_config.window_seconds,
                    hop_seconds=self.embedding_config.window_hop_seconds,
                    max_windows=self.embedding_config.max_query_windows,
                    min_segment_seconds=min(
                        self.embedding_config.min_segment_seconds, effective_minimum
                    ),
                )
            except ValueError as exc:
                warnings.append(f"{path.name}: no usable speech for embedding — skipped")
                logger.warning(
                    "enrollment_skip speaker=%s file=%s reason=no_usable_speech detail=%s",
                    speaker_id,
                    path.name,
                    exc,
                )
                if truncated:
                    break
                continue
            audio_hash = sha256(path.read_bytes()).hexdigest()
            processed.append(
                {
                    "path": path,
                    "embedding": query.centroid,
                    "speech_seconds": speech_seconds,
                    "quality": quality,
                    "activity_ratio": activity_ratio,
                    "clipping_ratio": clipping_ratio,
                    "audio_hash": audio_hash,
                    "channel_index": channel_index or 0,
                    "recording_id": recording_id,
                }
            )
            total_speech_seconds += speech_seconds
            if truncated:
                break

        if not processed:
            raise EnrollmentValidationError(
                "No usable speech in any of the provided file(s); "
                "at least one record must pass the audio checks"
            )
        if not (
            self.config.min_total_speech_seconds
            <= total_speech_seconds
            <= self.config.max_total_speech_seconds
        ):
            raise EnrollmentValidationError(
                f"Enrollment has {total_speech_seconds:.3f}s total speech; required range is "
                f"{self.config.min_total_speech_seconds:.3f}-"
                f"{self.config.max_total_speech_seconds:.3f}s"
            )

        added = duplicates = 0
        if isinstance(self.repository, SpeakerRepository) and self.config.aggregation in (
            "multi_reference",
            "sub_center",
        ):
            for item in processed:
                _, inserted = self.repository.add_reference(
                    speaker_id,
                    display_name,
                    self.embedder.model_key,
                    item["embedding"],
                    audio_sha256=item["audio_hash"],
                    source_name=item["path"].name,
                    recording_id=item["recording_id"],
                    channel_index=item["channel_index"],
                    speech_duration_seconds=item["speech_seconds"],
                    vad_activity_ratio=item["activity_ratio"],
                    clipping_ratio=item["clipping_ratio"],
                    quality_score=item["quality"],
                    extraction_config=self.extraction_config,
                    config_fingerprint=self.config_fingerprint,
                )
                added += int(inserted)
                duplicates += int(not inserted)
            if added:
                profile = self.repository.select_active_references(
                    speaker_id,
                    self.embedder.model_key,
                    limit=self.config.max_active_references,
                    quality_weight=self.config.quality_selection_weight,
                    diversity_weight=self.config.diversity_selection_weight,
                )
            else:
                profile = self.repository.get_profile(speaker_id, self.embedder.model_key)
            if rebuild_index and added:
                self.rebuild_search_index()
        else:
            embeddings = [item["embedding"] for item in processed]
            weights = [item["speech_seconds"] for item in processed]
            centroid = aggregate_embeddings(embeddings, weights)
            samples = [
                (item["path"].name, item["audio_hash"], item["speech_seconds"])
                for item in processed
            ]
            profile = self.repository.upsert_profile(
                speaker_id,
                display_name,
                self.embedder.model_key,
                centroid,
                len(processed),
                samples,
                extraction_config=self.extraction_config,
                config_fingerprint=self.config_fingerprint,
            )
            if isinstance(self.repository, SpeakerRepository):
                self.repository.delete_references(speaker_id, self.embedder.model_key)
                self.rebuild_search_index()
            else:
                self.search.add_or_update(profile)
                if hasattr(self.search, "revision"):
                    self.search.revision = self.repository.catalog_revision
                    self.search.save()
            added = len(processed)

        if self.config.store_reference_audio:
            speaker_folder = sha256(speaker_id.encode("utf-8")).hexdigest()[:24]
            destination = self.audio_store / speaker_folder / self.embedder.model_key
            destination.mkdir(parents=True, exist_ok=True)
            for index, item in enumerate(processed, start=1):
                source = item["path"]
                shutil.copy2(
                    source,
                    destination / f"{index:03d}_{item['audio_hash']}{source.suffix.lower()}",
                )

        return EnrollmentResult(
            speaker_id=speaker_id,
            reference_count=len(processed),
            speech_duration_seconds=total_speech_seconds,
            embedding_model=self.embedder.model_key,
            dimension=profile.dimension,
            added_reference_count=added,
            duplicate_reference_count=duplicates,
            active_reference_count=profile.reference_count,
            warnings=warnings,
        )
