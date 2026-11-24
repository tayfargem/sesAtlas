"""The headless speaker engine facade.

`SpeakerEngine` is the single entry point for speaker work: `process` a file
end to end, `identify` or `verify` a claimed identity, `diarize` a stream,
`embed` audio, `enroll` new speakers and `rebuild_index` after a catalog change.
Everything it needs is `sa_core` plus this package — no FastAPI, no uvicorn, no
Jinja, no NiceGUI — so the engine runs standalone in a script, a benchmark or
another service.

`create_speaker_engine` is the speaker-side composition root: a `SpeakerSettings`
in, a ready engine out. The host layer adds the things an engine must not know
about (emotion, speech-to-text, HTTP) on top of it.
"""

import logging
from collections import OrderedDict, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock
from time import perf_counter
from typing import Any

import numpy as np

from sa_core.audio import AudioPreprocessor, load_audio, slice_samples
from sa_core.diarization import create_diarizer
from sa_core.diarization.base import SpeakerDiarizer
from sa_core.diarization.postprocess import intersect_diarization as _intersect_diarization
from sa_core.diarization.postprocess import resolve_overlaps as _resolve_overlaps
from sa_core.diarization.refine import prune_spurious_clusters
from sa_core.exceptions import (
    InvalidAudioError,
    NoSpeechDetectedError,
    SpeakerRecognitionError,
)
from sa_core.types import (
    AudioData,
    AudioStream,
    DiarizedSegment,
    SpeechSegment,
    StageTiming,
)
from sa_core.utils import file_sha256
from sa_core.utils.request_context import request_id_context
from sa_core.vad import create_vad
from sa_core.vad.base import VoiceActivityDetector
from sa_speaker.calibration import apply_calibration
from sa_speaker.channel_role import (
    detect_our_channel,
    load_reference_embeddings_from_dir,
    load_reference_embeddings_from_repository,
)
from sa_speaker.config import (
    SpeakerSettings,
    compute_fingerprint,
    copy_settings,
    extract_extraction_config,
)
from sa_speaker.embedding.base import SpeakerEmbedder
from sa_speaker.embedding.factory import create_embedder, create_embedder_for_model
from sa_speaker.embedding.windowing import (
    aggregate_query_windows,
    embedding_windows,
    extract_windows,
)
from sa_speaker.enrollment import EnrollmentService
from sa_speaker.enrollment.service import ensure_profile_sub_centers
from sa_speaker.fusion import FusedSpeakerIdentifier, FusedSpeakerVerifier
from sa_speaker.identification import SpeakerIdentifier, SpeakerVerifier
from sa_speaker.persistence import SpeakerRepository
from sa_speaker.search import create_search_backend
from sa_speaker.search.base import SpeakerSearchBackend
from sa_speaker.types import (
    ChannelRoleResult,
    EnrollmentResult,
    ProcessingResult,
    SpeakerResult,
    VerificationResult,
)

logger = logging.getLogger("sa_speaker.engine")


@dataclass
class _StageEntry:
    """One decoded analysis stage, shared across the re-query methods.

    ``audio`` and ``streams`` are the result of :meth:`SpeakerEngine._load`
    (decode + preprocess); ``segments`` memoises the per-stream VAD + diarization
    result keyed by ``(stream label, allow_diarization, is_multichannel)``. Callers
    treat these as read-only (segregated clipped slices are already copied by
    :func:`sa_core.audio.slice_samples`), so a warm entry can be handed back to
    several re-query methods without re-running the expensive native stages.
    """

    audio: Any
    streams: list[AudioStream]
    segments: dict[tuple[str, bool, bool], list[DiarizedSegment]] = field(default_factory=dict)


class _StageCache:
    """Bounded, thread-safe, per-engine LRU of decoded analysis stages.

    Keyed by ``(file sha256, config fingerprint)`` so the same file under the same
    configuration is not decoded, VAD'd and diarized from scratch on every re-query
    (``identify_metrics``, ``detected_speaker_clips``, ``embed_query`` and
    ``diarize``). Service-scoped: one instance lives on one ``SpeakerEngine``, so a
    sibling engine never sees another caller's entries and there is no global state.
    A config change rebuilds the engine (and thus a fresh cache); the config
    fingerprint in the key is belt-and-braces against a reused engine.
    """

    def __init__(self, max_entries: int) -> None:
        if max_entries < 1:
            max_entries = 1
        self._max_entries = max_entries
        self._lock = RLock()
        self._entries: OrderedDict[tuple[str, str], _StageEntry] = OrderedDict()

    def load(self, key: tuple[str, str], builder: Any) -> tuple[_StageEntry, bool]:
        """Return ``(entry, was_hit)`` for ``key``.

        ``entry`` is the cached stage when present (``was_hit`` True); otherwise a
        freshly built entry is inserted and returned (``was_hit`` False). ``builder``
        is a zero-argument callable returning ``(audio, streams)``.
        """
        with self._lock:
            hit = self._entries.get(key)
            if hit is not None:
                self._entries.move_to_end(key)
                return hit, True
            audio, streams = builder()
            entry = _StageEntry(audio=audio, streams=streams)
            self._entries[key] = entry
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
            return entry, False

    def segments(
        self,
        entry: _StageEntry,
        stream: AudioStream,
        allow_diarization: bool,
        *,
        is_multichannel: bool,
        builder: Any,
    ) -> list[DiarizedSegment]:
        """Return cached or freshly computed VAD/diarization for one stream."""
        subkey = (stream.label, allow_diarization, is_multichannel)
        with self._lock:
            cached = entry.segments.get(subkey)
            if cached is not None:
                return list(cached)
        segments = builder()
        with self._lock:
            entry.segments[subkey] = list(segments)
        return segments


class SpeakerEngine:
    def __init__(
        self,
        config: SpeakerSettings,
        preprocessor: AudioPreprocessor,
        vad: VoiceActivityDetector,
        diarizer: SpeakerDiarizer,
        embedder: SpeakerEmbedder,
        identifier: SpeakerIdentifier,
        verifier: SpeakerVerifier,
        repository: SpeakerRepository,
        *,
        search: SpeakerSearchBackend | None = None,
        enrollment: EnrollmentService | None = None,
        stage_cache_max_entries: int = 8,
        fusion_embedders: dict[str, SpeakerEmbedder] | None = None,
        fusion_backends: dict[str, SpeakerSearchBackend] | None = None,
        fusion_identifiers: dict[str, SpeakerIdentifier] | None = None,
        fusion_verifiers: dict[str, SpeakerVerifier] | None = None,
        fusion_enrollments: dict[str, EnrollmentService] | None = None,
        fused_identifier: FusedSpeakerIdentifier | None = None,
        fused_verifier: FusedSpeakerVerifier | None = None,
    ):
        self.config = config
        self.preprocessor = preprocessor
        self.vad = vad
        self.diarizer = diarizer
        self.embedder = embedder
        self.identifier = identifier
        self.verifier = verifier
        self.repository = repository
        self.search = search
        self.enrollment = enrollment
        self.fusion_embedders = fusion_embedders or {}
        self.fusion_backends = fusion_backends or {}
        self.fusion_identifiers = fusion_identifiers or {}
        self.fusion_verifiers = fusion_verifiers or {}
        self.fusion_enrollments = fusion_enrollments or {}
        self.fused_identifier = fused_identifier
        self.fused_verifier = fused_verifier
        self._stage_cache = _StageCache(stage_cache_max_entries)
        self._config_fingerprint = compute_fingerprint(extract_extraction_config(config))
        self._channel_role_ref_lock = RLock()
        self._channel_role_ref_cache: tuple[Any, list[np.ndarray]] | None = None

    @property
    def is_fusion(self) -> bool:
        return bool(
            (getattr(self.config, "fusion", None) and self.config.fusion.enabled)
            or self.config.embedding.provider == "fusion"
        )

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
        is_multichannel: bool = False,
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
                min_cluster = float(getattr(self.config.diarization, "min_cluster_duration", 0.5))
                diarized = prune_spurious_clusters(
                    diarized, min_cluster_duration_seconds=min_cluster
                )
                if is_multichannel:
                    diarized = [
                        DiarizedSegment(
                            item.start_seconds,
                            item.end_seconds,
                            f"{stream.label}_{item.speaker_label}",
                        )
                        for item in diarized
                    ]
                return diarized
        return [
            DiarizedSegment(item.start_seconds, item.end_seconds, stream.label) for item in speech
        ]

    def _cached_load(self, path: str | Path, timing: StageTiming) -> _StageEntry:
        """Decode + preprocess ``path`` once per (sha256, config), then reuse it.

        Falls back to a non-cached decode when the file cannot be hashed (a
        synthetic path, a still-streaming upload, or an unreadable file): the
        analysis is then exactly the uncached path, just wrapped so callers share
        one code path. Only a file we can fingerprint participates in the cache.
        """
        try:
            digest = file_sha256(path)
        except OSError:
            audio, streams = self._load(path, timing)
            return _StageEntry(audio=audio, streams=streams)
        key = (digest, self._config_fingerprint)
        entry, _was_hit = self._stage_cache.load(key, lambda: self._load(path, timing))
        return entry

    def _cached_segments(
        self,
        entry: _StageEntry,
        stream: AudioStream,
        allow_diarization: bool,
        timing: StageTiming,
        *,
        is_multichannel: bool = False,
    ) -> list[DiarizedSegment]:
        """Return VAD/diarization segments for one stream, cached per decode entry."""
        return self._stage_cache.segments(
            entry,
            stream,
            allow_diarization,
            is_multichannel=is_multichannel,
            builder=lambda: self._segments(
                stream, allow_diarization, timing, is_multichannel=is_multichannel
            ),
        )

    def _embed_group(
        self, stream: AudioStream, segments: list[DiarizedSegment], timing: StageTiming
    ):
        start = perf_counter()
        if self.is_fusion and self.fusion_embedders:
            try:
                windows, durations = extract_windows(
                    stream,
                    segments,
                    window_seconds=self.config.embedding.window_seconds,
                    hop_seconds=self.config.embedding.window_hop_seconds,
                    max_windows=self.config.embedding.max_query_windows,
                    min_segment_seconds=self.config.embedding.min_segment_seconds,
                )
            except ValueError as exc:
                raise NoSpeechDetectedError(
                    "Speech was found, but no segment met embedding.min_segment_seconds"
                ) from exc

            primary_name = next(iter(self.fusion_embedders))
            primary_emb = self.fusion_embedders[primary_name]
            if hasattr(primary_emb, "embed_batch"):
                primary_matrix = np.asarray(
                    primary_emb.embed_batch(windows, stream.sample_rate), dtype=np.float32
                )
            else:
                primary_matrix = np.stack(
                    [primary_emb.embed(item, stream.sample_rate) for item in windows]
                )
            result = aggregate_query_windows(
                windows,
                durations,
                primary_matrix,
                segment_aggregation=self.config.embedding.segment_aggregation,
            )
            model_query_sets = {primary_name: result}
            for m_name, emb in self.fusion_embedders.items():
                if m_name == primary_name:
                    continue
                if hasattr(emb, "embed_batch"):
                    matrix = np.asarray(
                        emb.embed_batch(windows, stream.sample_rate), dtype=np.float32
                    )
                else:
                    matrix = np.stack([emb.embed(item, stream.sample_rate) for item in windows])
                model_query_sets[m_name] = aggregate_query_windows(
                    windows,
                    durations,
                    matrix,
                    segment_aggregation=self.config.embedding.segment_aggregation,
                )
            result.model_query_sets = model_query_sets
            timing.embedding_ms += (perf_counter() - start) * 1000
            if self.config.embedding.segment_aggregation == "centroid":
                result.weights = np.ones(result.windows.shape[0], dtype=np.float32)
            return result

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

    def process_with_tracks(
        self, path: str | Path, metric: str | None = None
    ) -> tuple[ProcessingResult, list[tuple[AudioStream, str, list[SpeechSegment]]]]:
        total_start = perf_counter()
        timing = StageTiming()
        warnings: list[str] = []
        audio, streams = self._load(path, timing)
        results = []
        tracks_for_emotion: list[tuple[AudioStream, str, list[SpeechSegment]]] = []
        diarization_used = self.config.diarization.enabled and len(streams) == 1
        is_multichannel = len(streams) > 1

        track_candidates: list[tuple[AudioStream, str, list[DiarizedSegment]]] = []
        last_no_speech: NoSpeechDetectedError | None = None
        active_streams = 0
        for stream in streams:
            try:
                segments = self._segments(
                    stream, diarization_used, timing, warnings, is_multichannel=is_multichannel
                )
            except NoSpeechDetectedError as exc:
                if not is_multichannel:
                    raise
                last_no_speech = exc
                warnings.append(f"No speech detected on stream '{stream.label}'")
                track_candidates.append((stream, stream.label, []))
                continue
            active_streams += 1
            groups: dict[str, list[DiarizedSegment]] = defaultdict(list)
            for item in segments:
                groups[item.speaker_label].append(item)
            for label, items in sorted(groups.items()):
                tracks_for_emotion.append(
                    (
                        stream,
                        label,
                        [SpeechSegment(item.start_seconds, item.end_seconds) for item in items],
                    )
                )
                track_candidates.append((stream, label, items))
        if is_multichannel and active_streams == 0 and last_no_speech is not None:
            raise last_no_speech

        # Multi-window query extraction across all tracks
        extracted_tracks: list[
            tuple[AudioStream, str, list[DiarizedSegment], list[np.ndarray], list[float]]
        ] = []
        all_windows: list[np.ndarray] = []
        track_slices: list[tuple[int, int] | None] = []

        for stream, label, items in track_candidates:
            try:
                windows, durations = extract_windows(
                    stream,
                    items,
                    window_seconds=self.config.embedding.window_seconds,
                    hop_seconds=self.config.embedding.window_hop_seconds,
                    max_windows=self.config.embedding.max_query_windows,
                    min_segment_seconds=self.config.embedding.min_segment_seconds,
                )
                start_idx = len(all_windows)
                all_windows.extend(windows)
                end_idx = len(all_windows)
                track_slices.append((start_idx, end_idx))
                extracted_tracks.append((stream, label, items, windows, durations))
            except ValueError:
                track_slices.append(None)
                extracted_tracks.append((stream, label, items, [], []))

        # Batched embedding call across all windows from all tracks
        all_matrices: np.ndarray | None = None
        all_matrices_by_model: dict[str, np.ndarray] = {}
        if all_windows:
            start_embed = perf_counter()
            sample_rate = streams[0].sample_rate
            if self.is_fusion and self.fusion_embedders:
                for m_name, emb in self.fusion_embedders.items():
                    if hasattr(emb, "embed_batch"):
                        batch_res = emb.embed_batch(all_windows, sample_rate)
                        mat = np.asarray(batch_res, dtype=np.float32)
                    else:
                        mat = np.stack([emb.embed(item, sample_rate) for item in all_windows])
                    if mat.ndim != 2 or mat.shape[0] != len(all_windows):
                        mat = np.stack([emb.embed(item, sample_rate) for item in all_windows])
                    all_matrices_by_model[m_name] = mat
                primary_name = next(iter(self.fusion_embedders))
                all_matrices = all_matrices_by_model[primary_name]
            else:
                if hasattr(self.embedder, "embed_batch"):
                    all_matrices = np.asarray(
                        self.embedder.embed_batch(all_windows, sample_rate), dtype=np.float32
                    )
                else:
                    all_matrices = np.stack(
                        [self.embedder.embed(item, sample_rate) for item in all_windows]
                    )
                if all_matrices.ndim != 2 or all_matrices.shape[0] != len(all_windows):
                    all_matrices = np.stack(
                        [self.embedder.embed(item, sample_rate) for item in all_windows]
                    )
            timing.embedding_ms += (perf_counter() - start_embed) * 1000

        # Score tracks
        for idx, (_stream, label, items, windows, durations) in enumerate(extracted_tracks):
            slice_range = track_slices[idx]
            if slice_range is None or all_matrices is None:
                if not diarization_used and len(streams) == 1:
                    raise NoSpeechDetectedError(
                        "Speech was found, but no segment met embedding.min_segment_seconds"
                    )
                result = SpeakerResult(
                    speaker_label=label,
                    identity=None,
                    decision="UNKNOWN",
                    similarity=None,
                    speech_duration_seconds=sum(item.duration_seconds for item in items),
                    segments=list(items),
                    reason=("NO_SPEECH" if not items else "INSUFFICIENT_SPEECH"),
                )
            else:
                start_i, end_i = slice_range
                matrix = all_matrices[start_i:end_i]
                embedding = aggregate_query_windows(
                    windows,
                    durations,
                    matrix,
                    segment_aggregation=self.config.embedding.segment_aggregation,
                )
                if self.is_fusion and self.fused_identifier:
                    embedding.model_query_sets = {
                        m_name: aggregate_query_windows(
                            windows,
                            durations,
                            all_matrices_by_model[m_name][start_i:end_i],
                            segment_aggregation=self.config.embedding.segment_aggregation,
                        )
                        for m_name in self.fusion_embedders
                    }
                    result, search_ms, decision_ms = self.fused_identifier.identify_timed(
                        embedding, label, list(items), metric
                    )
                else:
                    result, search_ms, decision_ms = self.identifier.identify_timed(
                        embedding, label, list(items), metric
                    )
                timing.search_ms += search_ms
                timing.decision_ms += decision_ms
            results.append(result)
        channel_role = self._detect_channel_role(audio)
        if channel_role is not None and channel_role.our_channel is not None:
            for item, (stream, *_rest) in zip(results, extracted_tracks, strict=False):
                if stream.source_channel is not None:
                    item.channel_role = (
                        "ours" if stream.source_channel == channel_role.our_channel else "customer"
                    )
        # Disambiguate duplicate matches across tracks within the same recording
        matched_identities: dict[str, int] = {}
        for index, item in enumerate(results):
            if item.decision == "MATCH" and item.identity:
                if item.identity in matched_identities:
                    prev_index = matched_identities[item.identity]
                    prev_score = results[prev_index].similarity or 0.0
                    curr_score = item.similarity or 0.0
                    loser_index = prev_index if curr_score > prev_score else index
                    winner_index = index if curr_score > prev_score else prev_index
                    matched_identities[item.identity] = winner_index
                    results[loser_index] = SpeakerResult(
                        speaker_label=results[loser_index].speaker_label,
                        identity=None,
                        decision="UNKNOWN",
                        similarity=results[loser_index].similarity,
                        speech_duration_seconds=results[loser_index].speech_duration_seconds,
                        candidates=results[loser_index].candidates,
                        segments=results[loser_index].segments,
                        reason="DUPLICATE_IDENTITY",
                        metric=results[loser_index].metric,
                        score_components=results[loser_index].score_components,
                        candidate_pool_size=results[loser_index].candidate_pool_size,
                        reference_evidence=results[loser_index].reference_evidence,
                        centroid_evidence=results[loser_index].centroid_evidence,
                        threshold=results[loser_index].threshold,
                        channel_role=results[loser_index].channel_role,
                    )
                else:
                    matched_identities[item.identity] = index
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
        return (
            ProcessingResult(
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
                channel_role=channel_role,
            ),
            tracks_for_emotion,
        )

    def _cached_channel_role_references(self) -> list[np.ndarray]:
        cfg = self.config.channel_role
        vad = self.vad if self.config.vad.enabled else None
        if cfg.references_dir is not None:
            ref_dir = cfg.references_dir
            if ref_dir.is_dir():
                entries: list[tuple[str, int, int]] = []
                for item in sorted(ref_dir.rglob("*")):
                    if item.is_file():
                        st = item.stat()
                        entries.append(
                            (item.relative_to(ref_dir).as_posix(), st.st_mtime_ns, st.st_size)
                        )
                cache_key: Any = (
                    "dir",
                    str(ref_dir.resolve()),
                    self.embedder.model_key,
                    self.config.audio.target_sample_rate,
                    cfg.window_seconds,
                    cfg.window_hop_seconds,
                    cfg.min_speech_seconds,
                    tuple(entries),
                )
            else:
                cache_key = ("dir_missing", str(ref_dir))
        else:
            cache_key = (
                "repo",
                cfg.reference_speaker_id,
                self.embedder.model_key,
                self.repository.catalog_revision,
            )

        with self._channel_role_ref_lock:
            if (
                self._channel_role_ref_cache is not None
                and self._channel_role_ref_cache[0] == cache_key
            ):
                return self._channel_role_ref_cache[1]

        if cfg.references_dir is not None:
            references = load_reference_embeddings_from_dir(
                cfg.references_dir,
                self.embedder,
                target_sample_rate=self.config.audio.target_sample_rate,
                vad=vad,
                window_seconds=cfg.window_seconds,
                window_hop_seconds=cfg.window_hop_seconds,
                min_speech_seconds=cfg.min_speech_seconds,
            )
        else:
            references = load_reference_embeddings_from_repository(
                self.repository,
                self.embedder.model_key,
                speaker_id=cfg.reference_speaker_id,
            )

        with self._channel_role_ref_lock:
            self._channel_role_ref_cache = (cache_key, references)
        return references

    def _run_channel_role(self, audio: AudioData) -> ChannelRoleResult:
        cfg = self.config.channel_role
        references = self._cached_channel_role_references()
        return detect_our_channel(
            audio,
            references,
            self.embedder,
            cfg,
            vad=self.vad if self.config.vad.enabled else None,
            target_sample_rate=self.config.audio.target_sample_rate,
        )

    def _detect_channel_role(self, audio: AudioData) -> ChannelRoleResult | None:
        if not self.config.channel_role.enabled:
            return None
        return self._run_channel_role(audio)

    def detect_channel_role(self, path: str | Path) -> ChannelRoleResult:
        """Identify our stereo channel from the un-trimmed head of ``path``."""
        return self._run_channel_role(load_audio(path))

    def process(self, path: str | Path, metric: str | None = None) -> ProcessingResult:
        result, _ = self.process_with_tracks(path, metric)
        return result

    def detected_speaker_clips(self, path: str | Path, speaker_label: str) -> dict[str, Any]:
        """Return the audio clips of one detected speaker from a re-run analysis.

        Analysis is deterministic for the same file and configuration (VAD and
        diarization depend only on the audio, not on catalog state), so
        re-running it reproduces the exact segments shown in the results panel.
        Clips are sliced from the same preprocessed stream the embedding used,
        which keeps the correct channel for stereo files. The result carries
        ``clips``, ``sample_rate``, ``stream_label`` and ``speech_seconds``.
        Raises ``KeyError`` when no speaker produced ``speaker_label``.
        """
        timing = StageTiming()
        entry = self._cached_load(path, timing)
        streams = entry.streams
        diarization_used = self.config.diarization.enabled and len(streams) == 1
        is_multichannel = len(streams) > 1
        for stream in streams:
            segments = self._cached_segments(
                entry, stream, diarization_used, timing, is_multichannel=is_multichannel
            )
            groups: dict[str, list[DiarizedSegment]] = defaultdict(list)
            for item in segments:
                groups[item.speaker_label].append(item)
            items = groups.get(speaker_label)
            if not items:
                continue
            return {
                "clips": [
                    slice_samples(stream, item.start_seconds, item.end_seconds).copy()
                    for item in items
                ],
                "sample_rate": stream.sample_rate,
                "stream_label": stream.label,
                "speech_seconds": sum(item.duration_seconds for item in items),
            }
        raise KeyError(f"No speaker labeled {speaker_label!r} was found in the analysis")

    def identify_metrics(self, path: str | Path, metrics: list[str]) -> list[SpeakerResult]:
        """Preprocess and embed once, then evaluate the same query with every metric."""
        timing = StageTiming()
        entry = self._cached_load(path, timing)
        streams = entry.streams
        diarization_used = self.config.diarization.enabled and len(streams) == 1
        is_multichannel = len(streams) > 1
        queries = []
        for stream in streams:
            segments = self._cached_segments(
                entry, stream, diarization_used, timing, is_multichannel=is_multichannel
            )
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
        embedding, label, query_segments = queries[0]
        target_identifier = (
            self.fused_identifier if (self.is_fusion and self.fused_identifier) else self.identifier
        )
        return [
            target_identifier.identify(embedding, label, query_segments, metric)
            for metric in metrics
        ]

    def embed_file(self, path: str | Path) -> np.ndarray:
        return self.embed_query(path).centroid

    def embed_query(self, path: str | Path):
        timing = StageTiming()
        entry = self._cached_load(path, timing)
        streams = entry.streams
        if len(streams) != 1:
            raise ValueError("Single embedding operations require one audio stream")
        segments = self._cached_segments(entry, streams[0], False, timing)
        return self._embed_group(streams[0], segments, timing)

    def verify(
        self, path: str | Path, speaker_id: str, metric: str | None = None
    ) -> VerificationResult:
        embedding = self.embed_query(path)
        if self.is_fusion and self.fused_verifier and self.fusion_embedders:
            profiles = {
                m: self.repository.get_profile(speaker_id, emb.model_key)
                for m, emb in self.fusion_embedders.items()
            }
            references_by_model = {
                m: self.repository.list_references(emb.model_key, speaker_id, active_only=True)
                for m, emb in self.fusion_embedders.items()
            }
            valid_profiles = {m: p for m, p in profiles.items() if p is not None}
            if not valid_profiles:
                return VerificationResult(
                    speaker_id=speaker_id,
                    decision="REJECT",
                    similarity=0.0,
                    threshold=self.config.verification.similarity_threshold,
                    metric=metric or self.config.search.metric,
                    score_components={},
                )
            return self.fused_verifier.verify(
                speaker_id, embedding, valid_profiles, references_by_model, metric
            )
        profile = self.repository.get_profile(speaker_id, self.embedder.model_key)
        references = self.repository.list_references(
            self.embedder.model_key, speaker_id, active_only=True
        )
        return self.verifier.verify(speaker_id, embedding, profile, references, metric)

    def diarize(self, path: str | Path) -> list[DiarizedSegment]:
        timing = StageTiming()
        entry = self._cached_load(path, timing)
        streams = entry.streams
        if len(streams) > 1:
            return [
                DiarizedSegment(0.0, stream.duration_seconds, stream.label) for stream in streams
            ]
        return self._cached_segments(entry, streams[0], True, timing)

    def identify(self, path: str | Path, metric: str | None = None) -> SpeakerResult:
        """Identify a single-speaker recording; see `process` for multi-speaker audio."""
        results = self.identify_metrics(path, [metric] if metric else [self.config.search.metric])
        return results[0]

    def enroll(
        self,
        speaker_id: str,
        files: Sequence[str | Path],
        display_name: str | None = None,
        **options: Any,
    ) -> EnrollmentResult:
        """Enroll a speaker through the engine's own enrollment service."""
        if self.is_fusion and self.fusion_enrollments:
            primary_res = None
            for _m, service in self.fusion_enrollments.items():
                res = service.enroll(speaker_id, files, display_name, **options)
                if primary_res is None:
                    primary_res = res
            return primary_res  # type: ignore[return-value]
        if self.enrollment is None:
            raise SpeakerRecognitionError(
                "This SpeakerEngine was built without an enrollment service"
            )
        return self.enrollment.enroll(speaker_id, files, display_name, **options)

    def rebuild_index(self) -> None:
        """Refresh the vector index from the catalog after a write."""
        if self.is_fusion and self.fusion_enrollments:
            for service in self.fusion_enrollments.values():
                service.rebuild_search_index()
            return
        if self.enrollment is not None:
            self.enrollment.rebuild_search_index()
            return
        if self.search is None:
            raise SpeakerRecognitionError("This SpeakerEngine was built without a search backend")
        self.search.rebuild(
            self.repository.list_profiles(self.embedder.model_key),
            self.repository.catalog_revision,
            self.repository.list_references(self.embedder.model_key) or None,
        )

    def close(self) -> None:
        self.repository.close()


def create_speaker_engine(
    config: SpeakerSettings,
    *,
    rebuild_search_index_on_mismatch: bool = False,
) -> SpeakerEngine:
    """Build the speaker-side service graph from a configuration.

    This is the speaker engine's own composition root. The host layer calls it
    and then layers emotion, speech-to-text and the API on top; nothing else in
    this package builds a repository, an embedder or a search backend.
    """
    preprocessor = AudioPreprocessor(config.audio)
    enrollment_preprocessor = AudioPreprocessor(
        config.enrollment.effective_audio_config(config.audio)
    )
    registration_preprocessor = (
        AudioPreprocessor(config.enrollment.registration_audio_config(config.audio))
        if config.enrollment.register_recordings_split
        else None
    )
    repository = SpeakerRepository(config.paths.database)
    try:
        fusion_enabled = bool(
            (getattr(config, "fusion", None) and config.fusion.enabled)
            or config.embedding.provider == "fusion"
        )
        if fusion_enabled:
            fusion_models = (
                list(config.fusion.models)
                if getattr(config, "fusion", None) and config.fusion.models
                else ["campplus", "redimnet2"]
            )
            fusion_embedders: dict[str, SpeakerEmbedder] = {}
            fusion_backends: dict[str, SpeakerSearchBackend] = {}
            fusion_identifiers: dict[str, SpeakerIdentifier] = {}
            fusion_verifiers: dict[str, SpeakerVerifier] = {}
            fusion_enrollments: dict[str, EnrollmentService] = {}

            config = copy_settings(
                config,
                update={
                    "search": config.search.model_copy(
                        update={
                            "duration_saturation_seconds": (
                                config.enrollment.duration_saturation_seconds
                            )
                        }
                    )
                },
            )
            vad = create_vad(config.vad, device=config.embedding.device)
            diarizer = create_diarizer(
                config.diarization, config.paths.models, device=config.embedding.device
            )

            for m in fusion_models:
                m_provider = f"fake_{m}" if config.embedding.provider == "fake" else m
                m_embedder = create_embedder_for_model(
                    m_provider, config.embedding, config.paths.models
                )
                fusion_embedders[m] = m_embedder

                m_config, _calibrated = apply_calibration(config, m_embedder.model_key)
                if m_config.search.backend == "faiss":
                    m_index_path = m_config.paths.index.with_name(
                        f"{m_config.paths.index.stem}_{m_embedder.model_key}{m_config.paths.index.suffix}"
                    )
                    m_config = copy_settings(
                        m_config,
                        update={"paths": m_config.paths.model_copy(update={"index": m_index_path})},
                    )

                if m_config.enrollment.aggregation == "sub_center":
                    ensure_profile_sub_centers(
                        repository,
                        m_embedder.model_key,
                        max_sub_centers=m_config.enrollment.max_sub_centers,
                        split_threshold=m_config.enrollment.sub_center_split_threshold,
                    )
                else:
                    repository.clear_sub_centers(m_embedder.model_key)

                m_search = create_search_backend(
                    m_config,
                    repository,
                    m_embedder.model_key,
                    m_embedder.dimension,
                    profile_mode=m_config.enrollment.aggregation,
                    rebuild_on_mismatch=rebuild_search_index_on_mismatch,
                )
                fusion_backends[m] = m_search

                fusion_identifiers[m] = SpeakerIdentifier(
                    m_search,
                    m_config.identification,
                    m_config.search.top_k,
                    enabled=m_config.identification.enabled and m_config.search.enabled,
                    default_metric=m_config.search.metric,
                )
                fusion_verifiers[m] = SpeakerVerifier(
                    m_config.verification,
                    m_config.search,
                    default_metric=m_config.search.metric,
                )
                fusion_enrollments[m] = EnrollmentService(
                    m_config.enrollment,
                    enrollment_preprocessor,
                    vad,
                    m_embedder,
                    repository,
                    m_search,
                    m_config.paths.enrollment,
                    m_config.embedding,
                    m_config,
                    diarizer=diarizer,
                    registration_preprocessor=registration_preprocessor,
                )

            fused_identifier = FusedSpeakerIdentifier(
                fusion_identifiers,
                config.fusion,
                top_k=config.search.top_k,
                default_metric=config.search.metric,
                open_set=config.identification.open_set,
            )
            fused_verifier = FusedSpeakerVerifier(
                fusion_verifiers,
                config.fusion,
            )

            primary_model = fusion_models[0]
            primary_embedder = fusion_embedders[primary_model]
            primary_search = fusion_backends[primary_model]
            primary_identifier = fusion_identifiers[primary_model]
            primary_verifier = fusion_verifiers[primary_model]
            primary_enrollment = fusion_enrollments[primary_model]

            return SpeakerEngine(
                config,
                preprocessor,
                vad,
                diarizer,
                primary_embedder,
                primary_identifier,
                primary_verifier,
                repository,
                search=primary_search,
                enrollment=primary_enrollment,
                fusion_embedders=fusion_embedders,
                fusion_backends=fusion_backends,
                fusion_identifiers=fusion_identifiers,
                fusion_verifiers=fusion_verifiers,
                fusion_enrollments=fusion_enrollments,
                fused_identifier=fused_identifier,
                fused_verifier=fused_verifier,
            )

        embedder = create_embedder(config.embedding, config.paths.models)
        config = copy_settings(
            config,
            update={
                "search": config.search.model_copy(
                    update={
                        "duration_saturation_seconds": config.enrollment.duration_saturation_seconds
                    }
                )
            },
        )
        config, _calibrated = apply_calibration(config, embedder.model_key)
        if config.enrollment.aggregation == "sub_center":
            ensure_profile_sub_centers(
                repository,
                embedder.model_key,
                max_sub_centers=config.enrollment.max_sub_centers,
                split_threshold=config.enrollment.sub_center_split_threshold,
            )
        else:
            repository.clear_sub_centers(embedder.model_key)
        search = create_search_backend(
            config,
            repository,
            embedder.model_key,
            embedder.dimension,
            profile_mode=config.enrollment.aggregation,
            rebuild_on_mismatch=rebuild_search_index_on_mismatch,
        )
        vad = create_vad(config.vad, device=config.embedding.device)
        diarizer = create_diarizer(
            config.diarization, config.paths.models, device=config.embedding.device
        )
        identifier = SpeakerIdentifier(
            search,
            config.identification,
            config.search.top_k,
            enabled=config.identification.enabled and config.search.enabled,
            default_metric=config.search.metric,
        )
        verifier = SpeakerVerifier(
            config.verification,
            config.search,
            default_metric=config.search.metric,
        )
        enrollment = EnrollmentService(
            config.enrollment,
            enrollment_preprocessor,
            vad,
            embedder,
            repository,
            search,
            config.paths.enrollment,
            config.embedding,
            config,
            diarizer=diarizer,
            registration_preprocessor=registration_preprocessor,
        )
        return SpeakerEngine(
            config,
            preprocessor,
            vad,
            diarizer,
            embedder,
            identifier,
            verifier,
            repository,
            search=search,
            enrollment=enrollment,
        )
    except Exception:
        repository.close()
        raise
