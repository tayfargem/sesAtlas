from __future__ import annotations

import logging
import shutil
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import Any

import numpy as np

from sa_core.audio import AudioPreprocessor, load_audio
from sa_core.config.models import AudioConfig
from sa_core.diarization.base import SpeakerDiarizer
from sa_core.diarization.postprocess import intersect_diarization, resolve_overlaps
from sa_core.exceptions import (
    AudioSkippedError,
    EnrollmentValidationError,
    InvalidAudioError,
    SpeakerNotFoundError,
    SpeakerRecognitionError,
)
from sa_core.types import (
    AudioStream,
    SpeechSegment,
)
from sa_core.utils import file_sha256, normalize_l2
from sa_core.utils.speaker_ids import generate_unique_speaker_id, recording_persona_ids
from sa_core.vad.base import VoiceActivityDetector
from sa_speaker.config import (
    EmbeddingConfig,
    EnrollmentConfig,
    SpeakerSettings,
    compute_fingerprint,
    extract_extraction_config,
)
from sa_speaker.embedding.base import SpeakerEmbedder
from sa_speaker.embedding.windowing import embedding_windows
from sa_speaker.persistence import SpeakerRepository
from sa_speaker.search.base import SpeakerSearchBackend
from sa_speaker.types import (
    EnrollmentResult,
    EnrollmentSourceContext,
    OwnerFolderReport,
    OwnerPersonaSkip,
    PersonaEnrollmentItem,
    RecordingEnrollmentResult,
)

from .centroids import aggregate_embeddings, generate_sub_centers

logger = logging.getLogger("sa_speaker.enrollment")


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


def _file_sha256(path: Path) -> str:
    """Digest of a reference's audio, which is half of its identity.

    Two enrollments of the same bytes must produce the same key or the catalog would
    treat one person as two; the shared helper is the single definition of how a file
    is digested.
    """
    return file_sha256(path)


def _segment_ranges(segments: Sequence[SpeechSegment], offset: float = 0.0) -> list[list[float]]:
    """Speech ranges as ``[start, end]`` second pairs, shifted by ``offset``.

    Playback seeks the original source file to these positions instead of the
    service keeping a copy of the audio. ``offset`` is where the embedded
    stream starts inside the file: the preprocessing head-crop plus, for
    spread sampling, the window position.
    """
    return [
        [round(item.start_seconds + offset, 3), round(item.end_seconds + offset, 3)]
        for item in segments
    ]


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
        app_config: SpeakerSettings | None = None,
        diarizer: SpeakerDiarizer | None = None,
        registration_preprocessor: AudioPreprocessor | None = None,
        _lock: RLock | None = None,
    ):
        self.config = config
        self.embedding_config = embedding_config or EmbeddingConfig(provider="fake")
        self.preprocessor = preprocessor
        self.vad = vad
        self.embedder = embedder
        self.repository = repository
        self.search = search
        self.audio_store = audio_store
        self.diarizer = diarizer
        self.registration_preprocessor = registration_preprocessor
        self.app_config = app_config
        self.extraction_config = extract_extraction_config(app_config) if app_config else {}
        self.config_fingerprint = compute_fingerprint(self.extraction_config)
        self._lock = _lock if _lock is not None else RLock()

    def with_audio_config(
        self, audio: AudioConfig, settings: SpeakerSettings | None = None
    ) -> EnrollmentService:
        """Return a run-scoped clone whose preprocessors honor ``audio``.

        The clone shares this service's VAD, embedder, repository, search
        backend and stores; only the audio contract is replaced and both
        preprocessors are rebuilt exactly as ``create_speaker_engine`` builds
        them, so an enrollment run can apply per-source record filters without
        touching the live service graph. Pass ``settings`` — the application
        configuration carrying the same ``audio`` — so the extraction
        fingerprint stays truthful; without it the clone keeps this service's
        settings for fingerprinting.
        """
        return EnrollmentService(
            self.config,
            AudioPreprocessor(self.config.effective_audio_config(audio)),
            self.vad,
            self.embedder,
            self.repository,
            self.search,
            self.audio_store,
            self.embedding_config,
            settings if settings is not None else self.app_config,
            diarizer=self.diarizer,
            registration_preprocessor=(
                AudioPreprocessor(self.config.registration_audio_config(audio))
                if self.config.register_recordings_split
                else None
            ),
            _lock=self._lock,
        )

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
                origin_seconds=audio.origin_seconds,
            )
        streams = self.preprocessor.streams(audio)
        if len(streams) == 1:
            return streams[0]
        # No explicit channel: use the configured mono merge (energy-select
        # when mono_merge says so), not a plain mean.
        return self.preprocessor.merged_stream(audio)

    def _iter_enrollment_samples(
        self,
        files: Sequence[str | Path],
        channel_indexes: Sequence[int | None] | None,
        recording_ids: Sequence[str | None] | None,
        *,
        apply_hard_filter: bool = True,
    ) -> Iterator[dict[str, Any]]:
        """Yield enrollment samples (stream + vad segments) for ``files``.

        A single file (or when spread sampling is disabled) yields one sample per file.
        For multiple files with ``spread_sampling`` enabled, speech is drawn round-robin
        from fixed windows of every file (e.g. the first 30s of each call, then the next
        30s, ...) so a speaker aggregated from many recordings receives a few-shot sample
        from as many of them as possible instead of only the earliest ones. The caller
        stops once the total-speech budget is reached and may truncate the final sample.

        ``apply_hard_filter=False`` (used by the detected-speaker save action)
        treats the input as already-vetted speech slices: the recording-level
        skip-short / tail-crop window rules (120s-style registration floor and
        the generic per-file duration/size floors) do not apply, so short but
        real utterances can enroll and long speakers are never clipped to a
        tail window.
        """
        spread = self.config.spread_sampling and len(files) > 1
        preprocessor = self.preprocessor
        if not apply_hard_filter and self.app_config is not None:
            relaxed = self.app_config.audio.model_copy(
                update={
                    "min_file_duration_seconds": 0.0,
                    "min_file_size_bytes": 0,
                    "analysis_window_origin": "full",
                }
            )
            preprocessor = AudioPreprocessor(relaxed)
        cache: dict[
            tuple[Path, int | None],
            tuple[AudioStream | None, list[SpeechSegment], dict[str, Any] | None],
        ] = {}
        cache_lock = RLock()

        def load(
            path: Path, channel_index: int | None
        ) -> tuple[AudioStream | None, list[SpeechSegment], dict[str, Any] | None]:
            # Keyed by channel too: the same file listed twice with different
            # channel_indexes is two different enrolment inputs, and a path-only
            # cache would silently embed the first channel for both.
            with cache_lock:
                cached = cache.get((path, channel_index))
            if cached is not None:
                return cached[0], cached[1], cached[2]
            try:
                audio = preprocessor.preprocess(
                    load_audio(path),
                    scope="enrollment",
                )
            except (AudioSkippedError, InvalidAudioError) as exc:
                skip: dict[str, Any] = {
                    "code": exc.code if isinstance(exc, AudioSkippedError) else "INVALID_AUDIO",
                    "reason": str(exc),
                }
                with cache_lock:
                    cache[(path, channel_index)] = (None, [], skip)
                return None, [], skip
            stream = self._stream(audio, channel_index)
            segments = self.vad.detect(stream)
            with cache_lock:
                cache[(path, channel_index)] = (stream, segments, None)
            return stream, segments, None

        workers = max(1, int(getattr(self.config, "workers", 1) or 1))
        if not spread:
            indexed_items = [
                (
                    Path(path_like),
                    channel_indexes[index] if channel_indexes is not None else None,
                    recording_ids[index] if recording_ids is not None else None,
                )
                for index, path_like in enumerate(files)
            ]
            chunk_size = workers if workers > 1 and len(indexed_items) > 1 else 1
            for start_idx in range(0, len(indexed_items), chunk_size):
                chunk = indexed_items[start_idx : start_idx + chunk_size]
                if len(chunk) > 1:
                    with ThreadPoolExecutor(max_workers=len(chunk)) as executor:
                        loaded_chunk = list(
                            executor.map(lambda item: load(item[0], item[1]), chunk)
                        )
                else:
                    loaded_chunk = [load(chunk[0][0], chunk[0][1])]
                for (path, channel_index, recording_id), (stream, segments, skip) in zip(
                    chunk, loaded_chunk, strict=True
                ):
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
        if workers > 1 and len(pairs) > 1:
            unique_keys = list(dict.fromkeys((p, ch) for p, ch, _ in pairs))
            if len(unique_keys) > 1:
                with ThreadPoolExecutor(max_workers=min(len(unique_keys), workers)) as executor:
                    list(executor.map(lambda item: load(item[0], item[1]), unique_keys))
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
                    # The slice starts at w0 inside the (possibly head-cropped)
                    # stream, so the window's file position is both offsets.
                    origin_seconds=stream.origin_seconds + w0,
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

    def has_profile(self, speaker_id: str) -> bool:
        """Whether the catalog already holds an active profile for this speaker.

        A batch run asks this before enrolling so its result can separate a
        newly created speaker from one whose references were extended. Only the
        active profile for the *current* model counts: a profile left behind by
        another embedding model is not a speaker the operator can already match.
        """
        try:
            self.repository.get_profile(speaker_id, self.embedder.model_key)
        except SpeakerNotFoundError:
            return False
        return True

    def rebuild_search_index(self) -> None:
        with self._lock:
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

    def purge_speaker(self, speaker_id: str) -> dict:
        """Hard-delete a speaker and every stored trace of it.

        The soft delete only flags rows; this operation removes them, so it
        serves data-destruction requests (a "right to be forgotten") that
        keeping embeddings, references, sample metadata or run history would
        violate. It also deletes the speaker's retained reference audio
        (the ``audio_store`` tree is keyed by a hash of the id) and rebuilds
        the search index. Irreversible; the returned summary names what was
        removed so the operator can record the erasure.
        """
        summary = self.repository.purge_speaker(speaker_id)
        audio_folder = self.audio_store / sha256(speaker_id.encode("utf-8")).hexdigest()[:24]
        audio_removed = audio_folder.exists()
        if audio_removed:
            shutil.rmtree(audio_folder, ignore_errors=True)
        self.rebuild_search_index()
        return {**summary, "audioStoreRemoved": audio_removed}

    def _resolve_persona_id(self, candidate: str, recording_id: str, suffix: str) -> str:
        """Return ``candidate`` when free or owned by this recording; else a unique id.

        Re-registering the same recording reuses its existing persona ids
        (references are appended). When reference rows exist the ownership
        check is exact (``recording_id`` column). Without them — centroid
        aggregation stores no reference rows — the deterministic persona id
        pattern (``{recording_id}`` or ``{recording_id}{suffix}{n}``) itself
        records ownership, so ids derived from this recording are reused.
        A colliding id that is not owned by this recording gets a random
        unique suffix instead.
        """
        if not self.repository.has_speaker(candidate):
            return candidate
        references = self.repository.list_references(
            self.embedder.model_key, candidate, active_only=False
        )
        if references:
            if any(item.recording_id == recording_id for item in references):
                return candidate
            return generate_unique_speaker_id(candidate, self.repository.has_speaker)
        if candidate == recording_id or candidate.startswith(f"{recording_id}{suffix}"):
            return candidate
        return generate_unique_speaker_id(candidate, self.repository.has_speaker)

    def _persona_anchor_embeddings(
        self, recording_id: str, suffix: str, limit: int
    ) -> dict[str, np.ndarray]:
        """Stored voice vectors of the personas this recording already owns.

        Split-registration ids follow the ``{recording_id}`` /
        ``{recording_id}{suffix}n`` pattern, so this recording's personas are
        discovered by probing that pattern, bounded by ``limit`` (the persona
        cap plus the new persona count — a rerun cannot have created more
        without also growing past what the pattern here can reach).
        Ownership follows the reference rows, or the pattern itself in
        centroid mode, which stores no reference rows. The anchor vector is
        the mean of this recording's reference embeddings, or the stored
        profile centroid.
        """
        model_key = self.embedder.model_key
        probe = [recording_id] if self.repository.has_speaker(recording_id) else []
        index = 1
        while len(probe) < limit and self.repository.has_speaker(f"{recording_id}{suffix}{index}"):
            probe.append(f"{recording_id}{suffix}{index}")
            index += 1
        anchors: dict[str, np.ndarray] = {}
        for speaker_id in probe:
            references = self.repository.list_references(model_key, speaker_id, active_only=False)
            if references:
                owned = [item for item in references if item.recording_id == recording_id]
                if owned:
                    anchors[speaker_id] = normalize_l2(
                        np.mean([item.embedding for item in owned], axis=0)
                    )
                continue
            if speaker_id != recording_id and not speaker_id.startswith(f"{recording_id}{suffix}"):
                continue
            try:
                profile = self.repository.get_profile(speaker_id, model_key)
                embedding = np.asarray(profile.embedding, dtype=np.float32)
            except (SpeakerNotFoundError, TypeError, ValueError):
                continue
            if embedding.size:
                anchors[speaker_id] = normalize_l2(embedding)
        return anchors

    def _assign_persona_ids(self, recording_id: str, embedded: list[dict[str, Any]]) -> list[str]:
        """Give every embedded persona an id, anchoring reruns to stored voices.

        A rerun's duration-ranked candidates used to be reused purely by
        pattern ownership, so a re-ranked clustering appended one person's
        voice to another person's persona. Now each new cluster centroid is
        matched against the stored voices of this recording's personas
        (cosine, greedy one-to-one, best similarity first, deterministic
        tie-break); a match reuses that persona's id — references still
        append — and everything else registers under the next free pattern
        id. Without stored personas the historical ``_resolve_persona_id``
        behaviour is unchanged.
        """
        suffix = self.config.registration_id_suffix
        anchors = self._persona_anchor_embeddings(
            recording_id, suffix, self.config.registration_max_personas + len(embedded)
        )
        if not anchors:
            return [
                self._resolve_persona_id(payload["candidate"], recording_id, suffix)
                for payload in embedded
            ]
        threshold = self.config.registration_rerun_match_threshold
        pairs: list[tuple[float, int, str]] = []
        for persona_index, payload in enumerate(embedded):
            vector = normalize_l2(np.asarray(payload["embedding"], dtype=np.float32))
            for speaker_id, stored in anchors.items():
                similarity = float(np.dot(vector, stored))
                if similarity >= threshold:
                    pairs.append((similarity, persona_index, speaker_id))
        pairs.sort(key=lambda item: (-item[0], item[1], item[2]))
        assigned: dict[int, str] = {}
        used: set[str] = set()
        for _, persona_index, speaker_id in pairs:
            if persona_index in assigned or speaker_id in used:
                continue
            assigned[persona_index] = speaker_id
            used.add(speaker_id)
        result: list[str] = []
        next_index = 1
        for persona_index in range(len(embedded)):
            if persona_index in assigned:
                result.append(assigned[persona_index])
                continue
            # An unmatched cluster never takes an existing persona's id (that
            # is the mis-merge this anchors away); it takes the next pattern
            # slot that no speaker owns yet, ownership-checked as a fallback
            # for foreign collisions.
            while True:
                candidate = f"{recording_id}{suffix}{next_index}"
                next_index += 1
                if (
                    candidate not in anchors
                    and candidate not in used
                    and not self.repository.has_speaker(candidate)
                ):
                    break
            resolved = self._resolve_persona_id(candidate, recording_id, suffix)
            used.add(resolved)
            result.append(resolved)
        return result

    def _split_allowed(self, stream: AudioStream) -> bool:
        if self.app_config is None:
            return True
        cap = self.app_config.diarization.max_stream_seconds
        return not (cap > 0 and stream.duration_seconds > cap)

    @property
    def _overlap_detection_enabled(self) -> bool:
        return bool(self.app_config and self.app_config.diarization.overlap_detection)

    def enroll_recording(
        self,
        recording_id: str,
        path: str | Path,
        *,
        display_name: str | None = None,
        rebuild_index: bool = True,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> RecordingEnrollmentResult:
        """Register every diarized speaker of one recording under derived ids.

        With ``config.register_recordings_split`` enabled and a diarizer
        available, a recording with several speakers produces
        ``544111_s1``, ``544111_s2`` ... ordered by speech duration; a single
        speaker registers as plain ``544111``. Existing persona ids are reused
        when they belong to this recording (append references). If splitting is
        off, diarization fails, or the stream exceeds
        ``diarization.max_stream_seconds``, the whole recording registers as
        ``{recording_id}`` with a warning.

        ``progress_cb(done, total, current)`` runs at every persona boundary
        so a controllable job can checkpoint (pause/stop) between speakers.
        """
        source = Path(path)
        if not source.is_file():
            raise EnrollmentValidationError(f"Recording file does not exist: {source}")
        preprocessor = self.registration_preprocessor or self.preprocessor
        try:
            audio = preprocessor.preprocess(load_audio(source), scope="enrollment")
        except (AudioSkippedError, InvalidAudioError) as exc:
            raise EnrollmentValidationError(str(exc)) from exc
        stream = self._stream(audio, None)
        warnings: list[str] = []
        personas: list[list[SpeechSegment]] = []
        split_applied = False
        if (
            self.config.register_recordings_split
            and self.diarizer is not None
            and self._split_allowed(stream)
        ):
            try:
                diarized = self.diarizer.diarize(stream)
            except SpeakerRecognitionError as exc:
                warnings.append(f"Diarization failed ({exc}); registering as one speaker")
                diarized = []
            if diarized:
                speech = self.vad.detect(stream)
                clipped = intersect_diarization(diarized, speech)
                if not self._overlap_detection_enabled:
                    clipped = resolve_overlaps(clipped)
                groups: dict[str, list[SpeechSegment]] = {}
                for item in clipped:
                    groups.setdefault(item.speaker_label, []).append(item)
                if groups:
                    split_applied = True
                    ranked = sorted(
                        groups.items(),
                        key=lambda kv: (
                            -sum(item.duration_seconds for item in kv[1]),
                            kv[0],
                        ),
                    )
                    cap = self.config.registration_max_personas
                    if len(ranked) > cap:
                        warnings.append(
                            f"{len(ranked)} speakers detected; registering the {cap} "
                            "with the most speech"
                        )
                        ranked = ranked[:cap]
                    personas = [list(items) for _, items in ranked]
                    if len(personas) == 1:
                        warnings.append(
                            "One speaker detected; registering the recording as a single speaker"
                        )
                        split_applied = False
        if not personas:
            split_applied = False
            personas = [list(self.vad.detect(stream))]

        persona_minimum = min(
            self.config.registration_min_persona_speech_seconds,
            self.config.min_reference_speech_seconds,
        )
        candidates = recording_persona_ids(
            recording_id, len(personas), self.config.registration_id_suffix
        )
        items: list[PersonaEnrollmentItem] = []
        embedded: list[dict[str, Any]] = []
        total_speech = 0.0
        audio_hash = _file_sha256(source)
        total_personas = len(personas)
        for index, segments in enumerate(personas):
            if progress_cb is not None:
                # Persona boundary: a controllable job pauses or stops here
                # instead of running to completion after being cancelled.
                progress_cb(index, total_personas, f"{recording_id} - Konuşmacı {index + 1}")
            speech_seconds = sum(item.duration_seconds for item in segments)
            if speech_seconds < persona_minimum:
                warning = (
                    f"{speech_seconds:.3f}s speech is below the "
                    f"{persona_minimum:.3f}s persona minimum — skipped"
                )
                warnings.append(warning)
                items.append(
                    PersonaEnrollmentItem(
                        speaker_id="",
                        persona_index=index + 1,
                        status="SKIPPED",
                        speech_duration_seconds=speech_seconds,
                        reference_count=0,
                        warnings=[warning],
                    )
                )
                continue
            quality, activity_ratio, clipping_ratio = self._quality(stream, speech_seconds)
            if clipping_ratio > self.config.max_clipping_ratio:
                warning = f"clipping ratio {clipping_ratio:.4f} exceeds the limit — skipped"
                warnings.append(warning)
                items.append(
                    PersonaEnrollmentItem(
                        speaker_id="",
                        persona_index=index + 1,
                        status="SKIPPED",
                        speech_duration_seconds=speech_seconds,
                        reference_count=0,
                        warnings=[warning],
                    )
                )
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
                        self.embedding_config.min_segment_seconds, persona_minimum
                    ),
                )
            except ValueError as exc:
                warning = f"no usable speech for embedding — skipped ({exc})"
                warnings.append(warning)
                items.append(
                    PersonaEnrollmentItem(
                        speaker_id="",
                        persona_index=index + 1,
                        status="SKIPPED",
                        speech_duration_seconds=speech_seconds,
                        reference_count=0,
                        warnings=[warning],
                    )
                )
                continue
            single = len(personas) == 1 and not split_applied
            persona_display = (
                display_name or recording_id
                if single
                else f"{display_name or recording_id} - Konuşmacı {index + 1}"
            )
            # The speaker id is resolved after the loop: anchoring a rerun's
            # clusters to stored voices needs every persona's embedding.
            embedded.append(
                {
                    "persona_index": index + 1,
                    "candidate": candidates[index],
                    "display_name": persona_display,
                    "embedding": query.centroid,
                    "speech_seconds": speech_seconds,
                    "quality": quality,
                    "activity_ratio": activity_ratio,
                    "snr_db": 0.0,
                    "clipping_ratio": clipping_ratio,
                    "audio_hash": audio_hash,
                    "speech_segments": _segment_ranges(segments, stream.origin_seconds),
                }
            )
            total_speech += speech_seconds

        if not embedded:
            raise EnrollmentValidationError("No usable speech for any speaker of the recording")

        speaker_ids = self._assign_persona_ids(recording_id, embedded)
        for payload, speaker_id in zip(embedded, speaker_ids, strict=True):
            payload["speaker_id"] = speaker_id
            items.append(
                PersonaEnrollmentItem(
                    speaker_id=speaker_id,
                    persona_index=payload["persona_index"],
                    status="ENROLLED",
                    speech_duration_seconds=payload["speech_seconds"],
                    reference_count=1,
                )
            )
        items.sort(key=lambda item: item.persona_index)

        if isinstance(self.repository, SpeakerRepository) and self.config.aggregation in (
            "multi_reference",
            "sub_center",
        ):
            inserted_any = False
            for payload in embedded:
                _, inserted = self.repository.add_reference(
                    payload["speaker_id"],
                    payload["display_name"],
                    self.embedder.model_key,
                    payload["embedding"],
                    audio_sha256=payload["audio_hash"],
                    source_name=source.name,
                    recording_id=recording_id,
                    channel_index=0,
                    speech_duration_seconds=payload["speech_seconds"],
                    vad_activity_ratio=payload["activity_ratio"],
                    snr_db=payload["snr_db"],
                    clipping_ratio=payload["clipping_ratio"],
                    quality_score=payload["quality"],
                    extraction_config=self.extraction_config,
                    config_fingerprint=self.config_fingerprint,
                    speech_segments=payload["speech_segments"],
                )
                inserted_any = inserted_any or inserted
                if inserted:
                    self.repository.select_active_references(
                        payload["speaker_id"],
                        self.embedder.model_key,
                        limit=self.config.max_active_references,
                        quality_weight=self.config.quality_selection_weight,
                        diversity_weight=self.config.diversity_selection_weight,
                    )
            added_refs = inserted_any
        else:
            for payload in embedded:
                self.repository.upsert_profile(
                    payload["speaker_id"],
                    payload["display_name"],
                    self.embedder.model_key,
                    payload["embedding"],
                    1,
                    [(source.name, payload["audio_hash"], payload["speech_seconds"])],
                    extraction_config=self.extraction_config,
                    config_fingerprint=self.config_fingerprint,
                )
            added_refs = bool(embedded)
        if rebuild_index and added_refs:
            self.rebuild_search_index()
        return RecordingEnrollmentResult(
            recording_id=recording_id,
            source_path=str(source),
            detected_speaker_count=len(personas),
            split_applied=split_applied,
            personas=items,
            total_speech_seconds=total_speech,
            warnings=warnings,
        )

    def enroll_owner_recordings(
        self,
        owner_id: str,
        recordings: Sequence[tuple[str, Path]],
        *,
        display_name: str | None = None,
        rebuild_index: bool = True,
        source_context: EnrollmentSourceContext | None = None,
    ) -> OwnerFolderReport:
        """Enroll one owner folder whose recordings may hold other parties.

        Every recording is diarized into personas; the persona voiceprints are
        clustered across the whole folder and the cluster present in the most
        recordings is attributed to ``owner_id``. The owner's speech becomes the
        references; every other cluster is reported in ``skipped_personas`` and
        left out, so a mixed call cannot contaminate the owner's profile with the
        other party. Without a diarizer the recording is one persona — the whole
        file is enrolled as the owner and a warning says so, because the
        separation could not be made.
        """
        from .owner import cluster_embeddings, select_owner_cluster

        preprocessor = self.registration_preprocessor or self.preprocessor
        persona_minimum = min(
            self.config.registration_min_persona_speech_seconds,
            self.config.min_reference_speech_seconds,
        )
        cap = self.config.registration_max_personas
        warnings: list[str] = []
        skipped: list[OwnerPersonaSkip] = []
        personas: list[dict[str, Any]] = []
        file_indexes: list[int] = []

        for file_index, (recording_id, path) in enumerate(recordings):
            try:
                audio = preprocessor.preprocess(load_audio(path), scope="enrollment")
            except (AudioSkippedError, InvalidAudioError) as exc:
                warnings.append(f"{recording_id}: {exc}")
                continue
            stream = self._stream(audio, None)
            groups: list[list[SpeechSegment]] = []
            if self.diarizer is not None and self._split_allowed(stream):
                try:
                    diarized = self.diarizer.diarize(stream)
                except SpeakerRecognitionError as exc:
                    warnings.append(
                        f"{recording_id}: diarization failed ({exc}); "
                        "registering the whole recording"
                    )
                    diarized = []
                if diarized:
                    speech = self.vad.detect(stream)
                    clipped = intersect_diarization(diarized, speech)
                    if not self._overlap_detection_enabled:
                        clipped = resolve_overlaps(clipped)
                    grouped: dict[str, list[SpeechSegment]] = {}
                    for item in clipped:
                        grouped.setdefault(item.speaker_label, []).append(item)
                    groups = sorted(
                        grouped.values(),
                        key=lambda segments: (
                            -sum(segment.duration_seconds for segment in segments),
                            segments[0].start_seconds,
                        ),
                    )
            if not groups:
                groups = [list(self.vad.detect(stream))]
            if len(groups) > cap:
                warnings.append(
                    f"{recording_id}: {len(groups)} speakers detected; keeping the "
                    f"{cap} with the most speech"
                )
                groups = groups[:cap]
            audio_hash = _file_sha256(path)
            for persona_index, segments in enumerate(groups, start=1):
                speech_seconds = sum(segment.duration_seconds for segment in segments)
                if speech_seconds < persona_minimum:
                    skipped.append(
                        OwnerPersonaSkip(
                            recording_id,
                            persona_index,
                            speech_seconds,
                            f"{speech_seconds:.3f}s speech is below the "
                            f"{persona_minimum:.3f}s persona minimum — skipped",
                        )
                    )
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
                            self.embedding_config.min_segment_seconds, persona_minimum
                        ),
                    )
                except ValueError as exc:
                    skipped.append(
                        OwnerPersonaSkip(
                            recording_id,
                            persona_index,
                            speech_seconds,
                            f"no usable speech for embedding — skipped ({exc})",
                        )
                    )
                    continue
                quality, activity_ratio, clipping_ratio = self._quality(stream, speech_seconds)
                if (
                    isinstance(self.repository, SpeakerRepository)
                    and clipping_ratio > self.config.max_clipping_ratio
                ):
                    skipped.append(
                        OwnerPersonaSkip(
                            recording_id,
                            persona_index,
                            speech_seconds,
                            f"clipping ratio {clipping_ratio:.4f} exceeds the limit — skipped",
                        )
                    )
                    continue
                personas.append(
                    {
                        "recording_id": recording_id,
                        "persona_index": persona_index,
                        "path": path,
                        "embedding": query.centroid,
                        "speech_seconds": speech_seconds,
                        "quality": quality,
                        "activity_ratio": activity_ratio,
                        "clipping_ratio": clipping_ratio,
                        "audio_hash": audio_hash,
                        "speech_segments": _segment_ranges(segments, stream.origin_seconds),
                    }
                )
                file_indexes.append(file_index)

        if not personas:
            return OwnerFolderReport(
                owner_id=owner_id,
                status="SKIPPED",
                reference_count=0,
                speech_duration_seconds=0.0,
                skipped_personas=skipped,
                warnings=[*warnings, "no usable speech in any recording of this folder"],
            )

        clusters = cluster_embeddings(
            [persona["embedding"] for persona in personas],
            similarity_threshold=self.config.owner_cluster_similarity,
        )
        owner_cluster = select_owner_cluster(
            clusters,
            file_indexes,
            [persona["speech_seconds"] for persona in personas],
        )
        owner_members = sorted(clusters[owner_cluster])
        for position, persona in enumerate(personas):
            if position in owner_members:
                continue
            skipped.append(
                OwnerPersonaSkip(
                    persona["recording_id"],
                    persona["persona_index"],
                    persona["speech_seconds"],
                    "speaker does not match the folder owner cluster — skipped",
                )
            )
        owner_personas = [personas[position] for position in owner_members]
        total_speech = sum(persona["speech_seconds"] for persona in owner_personas)
        owner_cluster_recordings = len({file_indexes[position] for position in owner_members})
        used_recordings: list[str] = []
        for persona in owner_personas:
            if persona["recording_id"] not in used_recordings:
                used_recordings.append(persona["recording_id"])

        if total_speech < self.config.min_total_speech_seconds:
            warnings.append(
                f"{total_speech:.3f}s owner speech is below the "
                f"{self.config.min_total_speech_seconds:.3f}s minimum — skipped"
            )
            return OwnerFolderReport(
                owner_id=owner_id,
                status="SKIPPED",
                reference_count=0,
                speech_duration_seconds=total_speech,
                used_recordings=used_recordings,
                skipped_personas=skipped,
                cluster_count=len(clusters),
                owner_cluster_recordings=owner_cluster_recordings,
                warnings=warnings,
            )

        name = display_name or owner_id
        if isinstance(self.repository, SpeakerRepository) and self.config.aggregation in (
            "multi_reference",
            "sub_center",
        ):
            added = 0
            for persona in owner_personas:
                _, inserted = self.repository.add_reference(
                    owner_id,
                    name,
                    self.embedder.model_key,
                    persona["embedding"],
                    audio_sha256=persona["audio_hash"],
                    source_name=persona["path"].name,
                    recording_id=persona["recording_id"],
                    channel_index=0,
                    speech_duration_seconds=persona["speech_seconds"],
                    vad_activity_ratio=persona["activity_ratio"],
                    snr_db=0.0,
                    clipping_ratio=persona["clipping_ratio"],
                    quality_score=persona["quality"],
                    extraction_config=self.extraction_config,
                    config_fingerprint=self.config_fingerprint,
                    source_relative_path=(
                        source_context.relative_path(persona["path"])
                        if source_context is not None
                        else None
                    ),
                    data_source_id=source_context.data_source_id if source_context else None,
                    data_source_name=source_context.data_source_name if source_context else None,
                    speech_segments=persona["speech_segments"],
                )
                added += int(inserted)
            if added:
                self.repository.select_active_references(
                    owner_id,
                    self.embedder.model_key,
                    limit=self.config.max_active_references,
                    quality_weight=self.config.quality_selection_weight,
                    diversity_weight=self.config.diversity_selection_weight,
                )
            if rebuild_index and added:
                self.rebuild_search_index()
        else:
            centroid = aggregate_embeddings(
                [persona["embedding"] for persona in owner_personas],
                [persona["speech_seconds"] for persona in owner_personas],
            )
            samples = [
                (persona["path"].name, persona["audio_hash"], persona["speech_seconds"])
                for persona in owner_personas
            ]
            if isinstance(self.repository, SpeakerRepository):
                self.repository.upsert_profile(
                    owner_id,
                    name,
                    self.embedder.model_key,
                    centroid,
                    len(owner_personas),
                    samples,
                    extraction_config=self.extraction_config,
                    config_fingerprint=self.config_fingerprint,
                )
                self.repository.delete_references(owner_id, self.embedder.model_key)
                if rebuild_index:
                    self.rebuild_search_index()
            else:
                profile = self.repository.upsert_profile(
                    owner_id,
                    name,
                    self.embedder.model_key,
                    centroid,
                    len(owner_personas),
                    samples,
                    extraction_config=self.extraction_config,
                    config_fingerprint=self.config_fingerprint,
                )
                self.search.add_or_update(profile)
                if hasattr(self.search, "revision"):
                    self.search.revision = self.repository.catalog_revision
                    self.search.save()

        return OwnerFolderReport(
            owner_id=owner_id,
            status="ENROLLED",
            reference_count=len(owner_personas),
            speech_duration_seconds=total_speech,
            used_recordings=used_recordings,
            skipped_personas=skipped,
            cluster_count=len(clusters),
            owner_cluster_recordings=owner_cluster_recordings,
            warnings=warnings,
        )

    def enroll(
        self,
        speaker_id: str,
        files: Sequence[str | Path],
        display_name: str | None = None,
        *,
        channel_indexes: Sequence[int | None] | None = None,
        recording_ids: Sequence[str | None] | None = None,
        rebuild_index: bool = True,
        defer_index_rebuild: bool = False,
        apply_hard_filter: bool = True,
        source_context: EnrollmentSourceContext | None = None,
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
        for sample in self._iter_enrollment_samples(
            files,
            channel_indexes,
            recording_ids,
            apply_hard_filter=apply_hard_filter,
        ):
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
                    # A head slice: the stream still starts where it did.
                    origin_seconds=stream.origin_seconds,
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
            audio_hash = _file_sha256(path)
            processed.append(
                {
                    "path": path,
                    "embedding": query.centroid,
                    "speech_seconds": speech_seconds,
                    "quality": quality,
                    "activity_ratio": activity_ratio,
                    "snr_db": 0.0,
                    "clipping_ratio": clipping_ratio,
                    "audio_hash": audio_hash,
                    "channel_index": channel_index or 0,
                    "recording_id": recording_id,
                    # File-relative speech ranges: the stream's origin carries
                    # any preprocessing head-crop and the spread-sampling
                    # window offset, keeping playback seek positions true.
                    "speech_segments": _segment_ranges(segments, stream.origin_seconds),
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

        effective_rebuild = rebuild_index and not defer_index_rebuild
        added = duplicates = 0
        with self._lock:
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
                        snr_db=item["snr_db"],
                        clipping_ratio=item["clipping_ratio"],
                        quality_score=item["quality"],
                        extraction_config=self.extraction_config,
                        config_fingerprint=self.config_fingerprint,
                        source_relative_path=(
                            source_context.relative_path(item["path"])
                            if source_context is not None
                            else None
                        ),
                        data_source_id=source_context.data_source_id if source_context else None,
                        data_source_name=source_context.data_source_name
                        if source_context
                        else None,
                        speech_segments=item["speech_segments"],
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
                if effective_rebuild and added:
                    self.rebuild_search_index()
            else:
                embeddings = [item["embedding"] for item in processed]
                weights = [item["speech_seconds"] for item in processed]
                centroid = aggregate_embeddings(embeddings, weights)
                samples = [
                    (item["path"].name, item["audio_hash"], item["speech_seconds"])
                    for item in processed
                ]
                if isinstance(self.repository, SpeakerRepository):
                    # Centroid aggregation replaces the stored voiceprint: the new
                    # profile is derived from this run's audio alone, so surface
                    # the dropped evidence instead of replacing it silently.
                    with suppress(SpeakerNotFoundError):
                        previous = self.repository.get_profile(speaker_id, self.embedder.model_key)
                        warnings.append(
                            "centroid aggregation replaces the previous voiceprint: "
                            f"{previous.reference_count} previously stored sample(s) "
                            "no longer contribute to this speaker's profile"
                        )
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
                    if effective_rebuild:
                        self.rebuild_search_index()
                elif not defer_index_rebuild:
                    self.search.add_or_update(profile)
                    if hasattr(self.search, "revision"):
                        self.search.revision = self.repository.catalog_revision
                        self.search.save()
                added = len(processed)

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
