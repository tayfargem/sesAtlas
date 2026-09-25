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
class StageTiming:
    audio_load_ms: float = 0.0
    preprocessing_ms: float = 0.0
    vad_ms: float = 0.0
    diarization_ms: float = 0.0
    embedding_ms: float = 0.0
    search_ms: float = 0.0
    decision_ms: float = 0.0
    total_ms: float = 0.0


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
class BatchEnrollmentItemResult:
    speaker_id: str
    status: str
    file_count: int
    display_name: str | None = None
    speech_duration_seconds: float | None = None
    error: str | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class BatchEnrollmentResult:
    source: str
    status: str
    total_speakers: int
    enrolled_count: int
    failed_count: int
    items: list[BatchEnrollmentItemResult]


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


@dataclass(slots=True)
class QueryEmbeddingSet:
    centroid: np.ndarray
    windows: np.ndarray
    weights: np.ndarray
