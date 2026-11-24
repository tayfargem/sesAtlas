"""Speaker identity, catalog and enrollment result types.

These are the dataclasses the speaker engine produces and consumes: embedding
candidates and results, catalog profiles and references, and every enrollment
report. The audio, segment and timing dataclasses they build on live in
`sa_core.types`.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np

from sa_core.types import (
    AudioStream as AudioStream,
)
from sa_core.types import (
    SpeechSegment,
    StageTiming,
)

ChannelRoleDecision = Literal["OURS_LEFT", "OURS_RIGHT", "UNDETERMINED"]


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


@dataclass(slots=True, frozen=True)
class SpeakerCandidate:
    speaker_id: str
    score: float
    internal_id: int | None = None
    metric: str = "cosine"
    score_components: dict[str, float] = field(default_factory=dict)
    reference_evidence: float | None = None
    centroid_evidence: float | None = None
    reference_count: int = 0
    candidate_pool_size: int = 0


@dataclass(slots=True)
class SpeakerResult:
    speaker_label: str
    identity: str | None
    decision: str
    similarity: float | None
    speech_duration_seconds: float
    candidates: list[SpeakerCandidate] = field(default_factory=list)
    segments: list[SpeechSegment] = field(default_factory=list)
    reason: str | None = None
    metric: str = "cosine"
    score_components: dict[str, float] = field(default_factory=dict)
    candidate_pool_size: int = 0
    reference_evidence: float | None = None
    centroid_evidence: float | None = None
    # The similarity threshold this metric's profile actually applied, so a score
    # can be read against the bar that judged it. `None` when no decision ran.
    threshold: float | None = None
    # Optional channel side role ("ours" | "customer") when IVR channel-role
    # detection is enabled and resolved a stereo channel assignment.
    channel_role: str | None = None


@dataclass(slots=True)
class ProcessingResult:
    file: str
    sample_rate: int
    channel_mode: str
    vad_enabled: bool
    diarization_enabled: bool
    embedding_model: str
    search_backend: str
    speakers: list[SpeakerResult]
    timing: StageTiming
    # Non-fatal notes surfaced to callers, e.g. "diarization skipped for a stream
    # longer than diarization.max_stream_seconds".
    warnings: list[str] = field(default_factory=list)
    # Initial stereo channel-role decision when `channel_role.enabled` is true.
    channel_role: ChannelRoleResult | None = None


@dataclass(slots=True)
class EnrollmentResult:
    speaker_id: str
    reference_count: int
    speech_duration_seconds: float
    embedding_model: str
    dimension: int
    status: str = "ENROLLED"
    added_reference_count: int = 0
    duplicate_reference_count: int = 0
    active_reference_count: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class EnrollmentSourceContext:
    """Where a run's audio came from, recorded on every reference it creates.

    A reference stores its file name because that is what the retained-audio
    folder is keyed by, which leaves no way to say which folder or which
    registered source a speaker was built from. This carries that, and is absent
    for a run whose audio did not come from a registered source (a CLI run, an
    upload) — the detail page then says so instead of printing an empty path.
    """

    root: Path
    data_source_id: str | None = None
    data_source_name: str | None = None

    def relative_path(self, path: Path) -> str | None:
        """``path`` relative to this context's root, or None when it is outside.

        A path outside the root (a temporary upload staging directory, a
        symlinked tree) has no meaningful relative form, so it is reported as
        unknown rather than as a chain of ``..``.
        """
        try:
            return path.resolve().relative_to(self.root).as_posix()
        except ValueError:
            return None


@dataclass(slots=True)
class BatchEnrollmentItemResult:
    speaker_id: str
    status: str
    file_count: int
    display_name: str | None = None
    speech_duration_seconds: float | None = None
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    # Whether the catalog held no profile for this speaker before the run, i.e.
    # the run created it rather than adding references to an existing one. The
    # result summary counts the two separately because "95 new" and "95 updated"
    # are different outcomes even though both are successes.
    is_new: bool = False


@dataclass(slots=True)
class BatchEnrollmentResult:
    source: str
    status: str
    total_speakers: int
    enrolled_count: int
    failed_count: int
    items: list[BatchEnrollmentItemResult]
    # Aggregates the operator reads at a glance, so the summary does not have to
    # re-derive them from `items`. `total_files` counts the audio files the run
    # considered (a "candidate record" is a file, not a speaker).
    total_files: int = 0
    new_count: int = 0
    existing_count: int = 0


@dataclass(slots=True)
class OwnerPersonaSkip:
    """One diarized speaker of an owner folder that was not enrolled.

    The mixed-recording case: a recording under an owner's folder holds the owner
    and other parties. Everything that is not attributed to the folder owner is
    reported here with the reason, so the detail page can say which parts of a
    call were deliberately left out instead of guessing from a thin profile.
    """

    recording_id: str
    persona_index: int
    speech_duration_seconds: float
    reason: str


@dataclass(slots=True)
class OwnerFolderReport:
    """Outcome of enrolling one owner folder under the owner-anchored layout.

    A folder names one owner; the recordings inside it may hold several people.
    ``used_recordings`` lists the calls whose owner-attributed speech became this
    speaker's references, and ``skipped_personas`` lists every detected speaker
    that was left out. ``owner_cluster_recordings`` is how many recordings voted
    for the winning cluster — the evidence that the constant party really is the
    folder's owner.
    """

    owner_id: str
    status: str  # ENROLLED or SKIPPED
    reference_count: int
    speech_duration_seconds: float
    used_recordings: list[str] = field(default_factory=list)
    skipped_personas: list[OwnerPersonaSkip] = field(default_factory=list)
    cluster_count: int = 0
    owner_cluster_recordings: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class PersonaEnrollmentItem:
    """Outcome for one diarized speaker of a single recording registration."""

    speaker_id: str
    persona_index: int
    status: str  # ENROLLED or SKIPPED
    speech_duration_seconds: float
    reference_count: int
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class RecordingEnrollmentResult:
    """Result of registering every diarized speaker of one recording."""

    recording_id: str
    source_path: str
    detected_speaker_count: int
    split_applied: bool
    personas: list[PersonaEnrollmentItem]
    total_speech_seconds: float
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class GsmRecordingReport:
    """Analysis outcome for one stereo recording inside a GSM phone-number folder."""

    phone_number: str
    file_path: Path
    left_energy: float
    right_energy: float
    left_speech_seconds: float
    right_speech_seconds: float
    correlation: float | None
    status: str  # VALID, CROSSTALK, MONO, ERROR, NAMED, SKIPPED_UNKNOWN, MONO_SKIP
    vote: str = ""  # side whose speech activity dominates; empty when not votable
    note: str | None = None
    direction: str | None = None  # filename direction term (gelen/giden) in naming mode

    @property
    def is_crosstalk(self) -> bool:
        return self.status == "CROSSTALK"


@dataclass(slots=True)
class GsmPhoneReport:
    """Per-phone-number aggregation with majority-voted channel roles."""

    phone_number: str
    recordings: list[GsmRecordingReport] = field(default_factory=list)
    left_customer_votes: int = 0
    right_customer_votes: int = 0

    @property
    def valid_count(self) -> int:
        return sum(item.status in ("VALID", "NAMED") for item in self.recordings)

    @property
    def crosstalk_count(self) -> int:
        return sum(item.is_crosstalk for item in self.recordings)

    @property
    def mono_count(self) -> int:
        return sum(item.status == "MONO" for item in self.recordings)

    @property
    def skipped_count(self) -> int:
        return sum(item.status in ("TOO_SHORT", "SMALL_FILE") for item in self.recordings)

    @property
    def error_count(self) -> int:
        return sum(item.status == "ERROR" for item in self.recordings)

    @property
    def assigned_left_role(self) -> str:
        """Majority role of the left channel; ties keep the left-is-customer default."""
        return "customer" if self.left_customer_votes >= self.right_customer_votes else "cc"

    @property
    def assigned_right_role(self) -> str:
        return "cc" if self.assigned_left_role == "customer" else "customer"


@dataclass(slots=True)
class GsmFolderReport:
    """Full analysis of a GSM root folder containing phone-number subdirectories."""

    root: Path
    phones: list[GsmPhoneReport] = field(default_factory=list)

    @property
    def total_recordings(self) -> int:
        return sum(len(phone.recordings) for phone in self.phones)

    @property
    def valid_recordings(self) -> int:
        return sum(
            item.status in ("VALID", "NAMED") for phone in self.phones for item in phone.recordings
        )

    @property
    def crosstalk_recordings(self) -> int:
        return sum(phone.crosstalk_count for phone in self.phones)


@dataclass(slots=True)
class VerificationResult:
    speaker_id: str
    decision: str
    similarity: float
    threshold: float
    metric: str = "cosine"
    score_components: dict[str, float] = field(default_factory=dict)
    reference_evidence: float | None = None
    centroid_evidence: float | None = None


@dataclass(slots=True)
class SpeakerProfile:
    internal_id: int
    speaker_id: str
    display_name: str | None
    embedding: np.ndarray
    model_key: str
    dimension: int
    reference_count: int
    normalized: bool
    metadata: dict[str, Any] = field(default_factory=dict)
    extraction_config: dict[str, Any] | None = None
    config_fingerprint: str | None = None
    sub_centers: list[np.ndarray] = field(default_factory=list)
    created_at: str | None = None
    updated_at: str | None = None


@dataclass(slots=True)
class SpeakerReference:
    internal_id: int
    speaker_internal_id: int
    speaker_id: str
    display_name: str | None
    embedding: np.ndarray
    model_key: str
    dimension: int
    audio_sha256: str
    source_name: str
    recording_id: str | None
    channel_index: int
    speech_duration_seconds: float
    vad_activity_ratio: float
    clipping_ratio: float
    quality_score: float
    active: bool
    normalized: bool = True
    snr_db: float = 0.0
    extraction_config: dict[str, Any] | None = None
    config_fingerprint: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    #: Path relative to the data source root, POSIX-style. Null when the audio did
    #: not come from a registered source.
    source_relative_path: str | None = None
    #: The registry id and name of that source, captured at enrolment so the record
    #: still reads sensibly after the source is renamed or removed.
    data_source_id: str | None = None
    data_source_name: str | None = None
    #: Speech ranges this reference covers, as ``[start, end]`` second pairs in the
    #: original file's timeline — any preprocessing head-crop (a tail-positioned
    #: analysis window) is folded in. Playback seeks the original source file to
    #: these instead of keeping a copy. Null for references enrolled before the
    #: column existed — the player then starts the file from zero.
    speech_segments: list[list[float]] | None = None


@dataclass(slots=True)
class EnrollmentRun:
    """One enrollment run: the settings it used and how it ended."""

    id: str
    created_at: str
    source_kind: str
    settings: dict[str, Any]
    model_key: str
    data_source_id: str | None = None
    data_source_name: str | None = None
    total_speakers: int = 0
    enrolled_count: int = 0
    failed_count: int = 0


@dataclass(slots=True)
class EnrollmentRunSpeaker:
    """One speaker's outcome inside an enrollment run."""

    run_id: str
    speaker_id: str
    status: str
    created_at: str
    is_new: bool = False
    file_count: int = 0
    speech_duration_seconds: float | None = None
    display_name: str | None = None


@dataclass(slots=True)
class SpeakerRunWarning:
    """A recording the run rejected, and the reason it gave."""

    run_id: str
    speaker_id: str
    source_name: str
    reason: str
    created_at: str


@dataclass(slots=True)
class QueryEmbeddingSet:
    centroid: np.ndarray
    windows: np.ndarray
    weights: np.ndarray
    model_query_sets: dict[str, Any] = field(default_factory=dict)
