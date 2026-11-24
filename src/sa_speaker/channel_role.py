"""IVR-based stereo channel role detection.

Stereo call-center recordings place our side (dynamic TTS IVR announcement +
agent) on one channel and the customer on the other, with left/right assignment
randomized per call. Because the IVR announcement is dynamic TTS whose text
varies per call, this module identifies the IVR voice by scoring sliding
windows from the un-trimmed head of each channel against reference speaker
embeddings of the IVR voice (e.g. the enrolled ``ROBOT`` profile or a directory
of IVR voice clips).

When confidence or channel separation is insufficient, the detector abstains
with ``decision="UNDETERMINED"`` rather than guessing.

Scope note: channel assignment is expected to stay fixed during a normal call
leg, but mid-call transfers or call forwarding can swap or mix channels. This
detector determines the initial (pre-transfer) channel assignment from the
recording head.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np

from sa_core.audio import AudioPreprocessor, load_audio, slice_samples
from sa_core.config.models import AudioConfig
from sa_core.exceptions import SpeakerNotFoundError
from sa_core.types import AudioData, AudioStream, SpeechSegment
from sa_core.utils.normalization import normalize_l2
from sa_core.utils.speaker_tags import ROBOT_SPEAKER_ID
from sa_core.vad.base import VoiceActivityDetector
from sa_speaker.config import ChannelRoleConfig
from sa_speaker.embedding.base import SpeakerEmbedder
from sa_speaker.persistence import SpeakerRepository

ChannelRoleDecision = Literal["OURS_LEFT", "OURS_RIGHT", "UNDETERMINED"]

_MIN_WINDOW_RMS = 1e-4
_AUDIO_EXTENSIONS = frozenset({".wav", ".flac", ".ogg", ".mp3"})


@dataclass(slots=True, frozen=True)
class ChannelRoleResult:
    """Result of identifying our channel from the stereo recording head."""

    decision: ChannelRoleDecision
    our_channel: int | None
    customer_channel: int | None
    reason: str
    scores: tuple[float | None, ...]
    margin: float | None
    head_seconds_analyzed: float
    matched_window_seconds: tuple[float, float] | None = None
    scope_note: str = "initial_head_pre_transfer"


def _normalize_references(reference_embeddings: Sequence[np.ndarray]) -> np.ndarray | None:
    """Return an L2-normalized ``(R, D)`` float32 matrix, or ``None`` if empty."""
    normalized: list[np.ndarray] = []
    for vec in reference_embeddings:
        arr = np.asarray(vec, dtype=np.float32).reshape(-1)
        if arr.size == 0 or not np.all(np.isfinite(arr)):
            continue
        norm = float(np.linalg.norm(arr))
        if norm <= 1e-8:
            continue
        normalized.append(arr / norm)
    if not normalized:
        return None
    return np.stack(normalized, axis=0)


def _extract_head_windows(
    stream: AudioStream,
    segments: Sequence[SpeechSegment],
    config: ChannelRoleConfig,
) -> list[tuple[float, float, np.ndarray]]:
    """Extract non-silent sliding windows from speech segments in the head."""
    windows: list[tuple[float, float, np.ndarray]] = []
    for segment in segments:
        if segment.duration_seconds < config.min_speech_seconds:
            continue
        if segment.duration_seconds <= config.window_seconds:
            waveform = slice_samples(stream, segment.start_seconds, segment.end_seconds)
            if waveform.size and float(np.sqrt(np.mean(waveform * waveform))) >= _MIN_WINDOW_RMS:
                windows.append((segment.start_seconds, segment.end_seconds, waveform))
            continue
        starts: list[float] = [
            float(value)
            for value in np.arange(
                segment.start_seconds,
                segment.end_seconds - config.window_seconds + 1e-9,
                config.window_hop_seconds,
            )
        ]
        final_start = segment.end_seconds - config.window_seconds
        if not starts or final_start - starts[-1] > 1e-6:
            starts.append(final_start)
        for start in starts:
            end = float(start + config.window_seconds)
            waveform = slice_samples(stream, float(start), end)
            if waveform.size and float(np.sqrt(np.mean(waveform * waveform))) >= _MIN_WINDOW_RMS:
                windows.append((float(start), end, waveform))

    if len(windows) > config.max_windows:
        indices = np.linspace(0, len(windows) - 1, config.max_windows, dtype=int)
        windows = [windows[int(idx)] for idx in indices]
    return windows


def _score_channel_head(
    stream: AudioStream,
    ref_matrix: np.ndarray,
    embedder: SpeakerEmbedder,
    config: ChannelRoleConfig,
    vad: VoiceActivityDetector | None,
) -> tuple[float | None, tuple[float, float] | None]:
    """Score one channel's head against IVR voice references.

    Returns ``(best_cosine_score, (window_start, window_end))`` or ``(None, None)``
    when the channel head contains no usable speech window.
    """
    if vad is not None:
        segments = vad.detect(stream)
    else:
        rms = (
            float(np.sqrt(np.mean(stream.samples * stream.samples))) if stream.samples.size else 0.0
        )
        segments = [SpeechSegment(0.0, stream.duration_seconds)] if rms >= _MIN_WINDOW_RMS else []

    windows = _extract_head_windows(stream, segments, config)
    if not windows:
        return None, None

    waveforms = [item[2] for item in windows]
    embeddings = embedder.embed_batch(waveforms, stream.sample_rate)
    embeddings = np.asarray(embeddings, dtype=np.float32)
    if embeddings.ndim == 1:
        embeddings = embeddings.reshape(1, -1)

    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
    valid_mask = (norms[:, 0] > 1e-8) & np.all(np.isfinite(embeddings), axis=1)
    if not np.any(valid_mask):
        return None, None

    normed = np.zeros_like(embeddings)
    normed[valid_mask] = embeddings[valid_mask] / norms[valid_mask]
    sim_matrix = normed @ ref_matrix.T
    sim_matrix[~valid_mask, :] = -np.inf

    best_flat = int(np.argmax(sim_matrix))
    best_win_idx = best_flat // sim_matrix.shape[1]
    best_score = float(sim_matrix[best_win_idx, best_flat % sim_matrix.shape[1]])
    return best_score, (windows[best_win_idx][0], windows[best_win_idx][1])


def detect_our_channel(
    audio: AudioData,
    reference_embeddings: Sequence[np.ndarray],
    embedder: SpeakerEmbedder,
    config: ChannelRoleConfig,
    *,
    vad: VoiceActivityDetector | None = None,
    target_sample_rate: int = 16000,
) -> ChannelRoleResult:
    """Identify which stereo channel carries our side from the un-trimmed head.

    Always inspects the raw head ``[0, config.head_seconds]`` of ``audio`` without
    tail cropping or mono downmixing. Abstains with ``decision="UNDETERMINED"``
    whenever input is not stereo, references are absent, no usable speech appears
    in the head, best score is below ``config.min_score``, or channel separation
    is below ``config.min_margin``.
    """
    head_duration = min(audio.duration_seconds, config.head_seconds)

    if audio.channels < 2:
        return ChannelRoleResult(
            decision="UNDETERMINED",
            our_channel=None,
            customer_channel=None,
            reason="MONO_INPUT",
            scores=(),
            margin=None,
            head_seconds_analyzed=head_duration,
        )
    if audio.channels > 2:
        return ChannelRoleResult(
            decision="UNDETERMINED",
            our_channel=None,
            customer_channel=None,
            reason="NON_STEREO_INPUT",
            scores=(),
            margin=None,
            head_seconds_analyzed=head_duration,
        )

    ref_matrix = _normalize_references(reference_embeddings)
    if ref_matrix is None:
        return ChannelRoleResult(
            decision="UNDETERMINED",
            our_channel=None,
            customer_channel=None,
            reason="NO_REFERENCES",
            scores=(None, None),
            margin=None,
            head_seconds_analyzed=head_duration,
        )

    if head_duration < config.min_speech_seconds:
        return ChannelRoleResult(
            decision="UNDETERMINED",
            our_channel=None,
            customer_channel=None,
            reason="TOO_SHORT",
            scores=(None, None),
            margin=None,
            head_seconds_analyzed=head_duration,
        )

    head_samples = min(audio.samples.shape[1], int(round(audio.sample_rate * config.head_seconds)))
    head_audio = AudioData(
        samples=np.ascontiguousarray(audio.samples[:, :head_samples], dtype=np.float32),
        sample_rate=audio.sample_rate,
        source=audio.source,
    )
    if head_audio.sample_rate != target_sample_rate:
        preprocessor = AudioPreprocessor(
            AudioConfig(target_sample_rate=target_sample_rate, normalization="none")
        )
        head_audio = preprocessor.preprocess(head_audio, scope="inference")

    channel_scores: list[float | None] = []
    channel_windows: list[tuple[float, float] | None] = []
    for ch in (0, 1):
        stream = AudioStream(
            label=f"CHANNEL_{ch}",
            samples=np.ascontiguousarray(head_audio.samples[ch], dtype=np.float32),
            sample_rate=head_audio.sample_rate,
            source_channel=ch,
        )
        score, window = _score_channel_head(stream, ref_matrix, embedder, config, vad)
        channel_scores.append(score)
        channel_windows.append(window)

    scores_tuple = (channel_scores[0], channel_scores[1])
    if scores_tuple[0] is None and scores_tuple[1] is None:
        return ChannelRoleResult(
            decision="UNDETERMINED",
            our_channel=None,
            customer_channel=None,
            reason="NO_SPEECH_IN_HEAD",
            scores=scores_tuple,
            margin=None,
            head_seconds_analyzed=head_audio.duration_seconds,
        )

    s0 = scores_tuple[0] if scores_tuple[0] is not None else float("-inf")
    s1 = scores_tuple[1] if scores_tuple[1] is not None else float("-inf")
    best_ch = 0 if s0 >= s1 else 1
    best_score = scores_tuple[best_ch]
    assert best_score is not None

    other_score = scores_tuple[1 - best_ch]
    effective_other = max(0.0, other_score) if other_score is not None else 0.0
    margin = best_score - effective_other

    if best_score < config.min_score:
        return ChannelRoleResult(
            decision="UNDETERMINED",
            our_channel=None,
            customer_channel=None,
            reason="LOW_CONFIDENCE",
            scores=scores_tuple,
            margin=margin,
            head_seconds_analyzed=head_audio.duration_seconds,
        )

    if margin < config.min_margin:
        return ChannelRoleResult(
            decision="UNDETERMINED",
            our_channel=None,
            customer_channel=None,
            reason="AMBIGUOUS",
            scores=scores_tuple,
            margin=margin,
            head_seconds_analyzed=head_audio.duration_seconds,
        )

    decision: ChannelRoleDecision = "OURS_LEFT" if best_ch == 0 else "OURS_RIGHT"
    return ChannelRoleResult(
        decision=decision,
        our_channel=best_ch,
        customer_channel=1 - best_ch,
        reason="MATCHED",
        scores=scores_tuple,
        margin=margin,
        head_seconds_analyzed=head_audio.duration_seconds,
        matched_window_seconds=channel_windows[best_ch],
    )


def load_reference_embeddings_from_repository(
    repository: SpeakerRepository,
    model_key: str,
    speaker_id: str = ROBOT_SPEAKER_ID,
) -> list[np.ndarray]:
    """Load IVR reference embeddings from an enrolled speaker profile (default ``ROBOT``).

    Returns active reference embeddings when present, falling back to profile
    sub-centers and centroid. Returns an empty list if the speaker is not enrolled
    for ``model_key``.
    """
    try:
        profile = repository.get_profile(speaker_id, model_key)
    except SpeakerNotFoundError:
        return []

    references = repository.list_references(
        external_id=speaker_id,
        model_key=model_key,
        active_only=True,
    )
    vectors: list[np.ndarray] = [normalize_l2(ref.embedding) for ref in references]
    if profile.sub_centers:
        vectors.extend(normalize_l2(center) for center in profile.sub_centers)
    vectors.append(normalize_l2(profile.embedding))
    return vectors


def load_reference_embeddings_from_dir(
    references_dir: Path,
    embedder: SpeakerEmbedder,
    *,
    target_sample_rate: int = 16000,
) -> list[np.ndarray]:
    """Embed audio files in ``references_dir`` as IVR voice reference vectors."""
    if not references_dir.is_dir():
        return []

    audio_paths = sorted(
        path
        for path in references_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in _AUDIO_EXTENSIONS
    )
    if not audio_paths:
        return []

    preprocessor = AudioPreprocessor(
        AudioConfig(
            target_sample_rate=target_sample_rate,
            channel_mode="mono",
            normalization="peak",
        )
    )
    vectors: list[np.ndarray] = []
    for path in audio_paths:
        raw = load_audio(path)
        prepared = preprocessor.preprocess(raw, scope="inference")
        mono = preprocessor.merged_stream(prepared).samples
        if mono.size == 0 or float(np.sqrt(np.mean(mono * mono))) < _MIN_WINDOW_RMS:
            continue
        vectors.append(normalize_l2(embedder.embed(mono, prepared.sample_rate)))
    return vectors
