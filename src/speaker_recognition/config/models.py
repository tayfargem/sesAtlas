import json
from enum import StrEnum
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from speaker_recognition.utils.device import DevicePreference


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppMode(StrEnum):
    embed = "embed"
    verify = "verify"
    identify = "identify"
    diarize = "diarize"
    full = "full"
    benchmark = "benchmark"
    emotion = "emotion"


class AppConfig(StrictModel):
    mode: AppMode = AppMode.identify
    device: DevicePreference = "auto"


class PathsConfig(StrictModel):
    database: Path = Path("data/database/speakers.db")
    index: Path = Path("data/indexes/speakers.faiss")
    models: Path = Path("models")
    enrollment: Path = Path("data/enrollment")
    calibration: Path = Path("data/calibration/matching.json")
    data_sources: Path = Path("data/data-sources.db")


class AudioConfig(StrictModel):
    target_sample_rate: int = Field(16000, gt=0)
    channel_mode: Literal["auto", "mono", "split_channels"] = "auto"
    prefer_channel_separation: bool = True
    max_duration_seconds: float = Field(25.0, gt=0)
    over_duration_policy: Literal["reject", "truncate"] = "reject"
    analysis_window_origin: Literal["full", "head", "tail"] = "full"
    analysis_window_seconds: float | None = Field(None, ge=0)
    mono_merge: Literal["mean", "energy_select"] = "mean"
    merge_window_seconds: float = Field(1.0, gt=0)
    min_file_duration_seconds: float = Field(0.0, ge=0)
    min_file_size_bytes: int = Field(0, ge=0)
    skip_policy: Literal["skip", "error"] = "skip"


class VadRobustnessConfig(StrictModel):
    enabled: bool = True
    target_frame_rms_dbfs: float = Field(-23.0, le=0.0)
    max_gain_db: float = Field(20.0, ge=0.0, le=60.0)
    peak_ceiling_dbfs: float = Field(-1.0, le=0.0)
    frame_duration_ms: int = Field(20, ge=10, le=100)
    frame_percentile: float = Field(95.0, gt=0.0, le=100.0)
    silence_threshold_dbfs: float = Field(-60.0, le=0.0)
    retry_thresholds: tuple[float, ...] = (0.40, 0.30)

    @model_validator(mode="after")
    def validate_retry_thresholds(self) -> "VadRobustnessConfig":
        if any(not 0.0 <= threshold <= 1.0 for threshold in self.retry_thresholds):
            raise ValueError("vad.robustness.retry_thresholds must be between 0 and 1")
        if self.peak_ceiling_dbfs <= -100.0:
            raise ValueError("vad.robustness.peak_ceiling_dbfs must be greater than -100")
        return self


class VadConfig(StrictModel):
    enabled: bool = True
    provider: Literal["silero", "fake"] = "silero"
    threshold: float = Field(0.5, ge=0, le=1)
    min_speech_duration_ms: int = Field(250, ge=0)
    min_silence_duration_ms: int = Field(100, ge=0)
    robustness: VadRobustnessConfig = Field(default_factory=VadRobustnessConfig)


class DiarizationConfig(StrictModel):
    enabled: bool = False
    provider: Literal["sherpa_onnx", "fake"] = "sherpa_onnx"
    expected_speakers: int | None = Field(None, ge=1)
    min_speakers: int = Field(1, ge=1)
    max_speakers: int = Field(4, ge=1)
    overlap_detection: bool = False
    clustering_threshold: float = Field(0.5, gt=0, lt=1)
    # 0 = unlimited. Streams longer than this bound fall back to VAD-only
    # segmentation (no diarization) so an unbounded full-file diarization pass
    # (the heaviest native step) can be capped.
    max_stream_seconds: float = Field(0, ge=0)

    @model_validator(mode="after")
    def validate_speaker_range(self) -> "DiarizationConfig":
        if self.min_speakers > self.max_speakers:
            raise ValueError("min_speakers cannot exceed max_speakers")
        if (
            self.expected_speakers
            and not self.min_speakers <= self.expected_speakers <= self.max_speakers
        ):
            raise ValueError("expected_speakers must be within min/max range")
        return self


class EmbeddingConfig(StrictModel):
    provider: Literal["redimnet2", "campplus", "ecapa", "fake"] = "campplus"
    model: str = "campplus_cn_common"
    device: DevicePreference = "auto"
    l2_normalize: bool = True
    batch_size: int = Field(8, ge=1)
    min_segment_seconds: float = Field(1.0, gt=0)
    segment_aggregation: Literal["centroid", "duration_weighted_centroid"] = (
        "duration_weighted_centroid"
    )
    window_seconds: float = Field(3.0, gt=0)
    window_hop_seconds: float = Field(1.5, gt=0)
    max_query_windows: int = Field(6, ge=1)

    @model_validator(mode="after")
    def validate_windowing(self) -> "EmbeddingConfig":
        if self.window_hop_seconds > self.window_seconds:
            raise ValueError("embedding.window_hop_seconds cannot exceed window_seconds")
        return self


class EmotionConfig(StrictModel):
    enabled: bool = False
    provider: Literal["emotion2vec", "fake"] = "emotion2vec"
    model: Literal["emotion2vec_plus_base", "emotion2vec_plus_large"] = "emotion2vec_plus_base"
    device: DevicePreference = "auto"
    window_seconds: float = Field(10.0, gt=0)
    hop_seconds: float = Field(5.0, gt=0)
    min_speech_seconds: float = Field(1.0, gt=0)

    @model_validator(mode="after")
    def validate_windowing(self) -> "EmotionConfig":
        if self.hop_seconds > self.window_seconds:
            raise ValueError("emotion.hop_seconds cannot exceed emotion.window_seconds")
        if self.min_speech_seconds > self.window_seconds:
            raise ValueError("emotion.min_speech_seconds cannot exceed emotion.window_seconds")
        return self


class STTConfig(StrictModel):
    enabled: bool = False
    provider: Literal["faster_whisper", "wav2vec2", "noisy_whisper"] = "faster_whisper"
    model: str = "ogulcanakca/faster-whisper-small-tr"
    device: DevicePreference = "auto"
    compute_type: Literal["int8", "float16", "float32"] = "int8"
    output_directory: Path = Path("data/transcripts")


class FaissConfig(StrictModel):
    index_type: Literal["flat_ip", "ivf_flat", "hnsw"] = "flat_ip"
    use_gpu: bool = False
    nlist: int = Field(
        64, ge=1, description="IVF cluster count for approximate float/binary indices"
    )
    nprobe: int = Field(4, ge=1, description="IVF clusters probed per query")

    @model_validator(mode="after")
    def validate_index_clusters(self) -> "FaissConfig":
        if self.index_type == "ivf_flat" and self.nprobe > self.nlist:
            raise ValueError("search.faiss.nprobe cannot exceed search.faiss.nlist")
        return self


class HybridMetricConfig(StrictModel):
    cosine_weight: float = Field(0.8, ge=0, le=1)
    hamming_weight: float = Field(0.2, ge=0, le=1)

    @model_validator(mode="after")
    def validate_weights(self) -> "HybridMetricConfig":
        if abs(self.cosine_weight + self.hamming_weight - 1.0) > 1e-6:
            raise ValueError("search.hybrid cosine_weight and hamming_weight must sum to 1")
        return self


class SigmoidCalibrationProfile(StrictModel):
    enabled: bool = False
    sigmoid_a: float = Field(1.0, description="Platt scaling slope")
    sigmoid_b: float = Field(0.0, description="Platt scaling intercept")


class ScoreCalibrationConfig(StrictModel):
    enabled: bool = False
    sigmoid_a: float = Field(1.0, description="Legacy default Platt scaling slope")
    sigmoid_b: float = Field(0.0, description="Legacy default Platt scaling intercept")
    metric_profiles: dict[str, SigmoidCalibrationProfile] = Field(
        default_factory=lambda: {
            metric: SigmoidCalibrationProfile()
            for metric in ("cosine", "l2", "hamming", "hybrid")
        }
    )

    @model_validator(mode="after")
    def validate_metric_profiles(self) -> "ScoreCalibrationConfig":
        missing = {"cosine", "l2", "hamming", "hybrid"} - set(self.metric_profiles)
        if missing:
            raise ValueError(
                "search.score_calibration.metric_profiles is missing: "
                + ", ".join(sorted(missing))
            )
        return self

    def for_metric(self, metric: str) -> SigmoidCalibrationProfile:
        profile = self.metric_profiles[metric]
        if (
            self.enabled
            and not profile.enabled
            and profile.sigmoid_a == 1.0
            and profile.sigmoid_b == 0.0
        ):
            return SigmoidCalibrationProfile(
                enabled=True, sigmoid_a=self.sigmoid_a, sigmoid_b=self.sigmoid_b
            )
        return profile


MatchingMetric = Literal["cosine", "l2", "hamming", "hybrid"]
L2Transform = Literal["linear", "exponential", "squared"]


class SearchConfig(StrictModel):
    enabled: bool = True
    backend: Literal["numpy", "faiss"] = "faiss"
    metric: MatchingMetric = "hybrid"
    l2_transform: L2Transform = "linear"
    top_k: int = Field(5, ge=1)
    reference_top_k: int = Field(200, ge=1)
    centroid_top_k: int = Field(50, ge=1)
    max_candidate_speakers: int = Field(100, ge=1)
    rerank_top_m: int = Field(3, ge=1)
    reference_evidence_weight: float = Field(0.75, ge=0, le=1)
    centroid_evidence_weight: float = Field(0.25, ge=0, le=1)
    simhash_bits: Literal[256] = 256
    simhash_seed: int = 1701
    require_calibration: bool = False
    hybrid: HybridMetricConfig = Field(default_factory=HybridMetricConfig)
    score_calibration: ScoreCalibrationConfig = Field(default_factory=ScoreCalibrationConfig)
    duration_saturation_seconds: float = Field(
        10.0,
        gt=0,
        description="Reference quality weighting cap; kept in sync with enrollment setting",
    )
    vad_activity_weight: float = Field(0.0, ge=0, le=1)
    snr_weight: float = Field(0.0, ge=0, le=1)
    snr_saturation_db: float = Field(20.0, gt=0)
    on_mismatch: Literal["fail", "rebuild"] = "fail"
    faiss: FaissConfig = Field(default_factory=FaissConfig)

    @model_validator(mode="after")
    def validate_evidence_weights(self) -> "SearchConfig":
        if abs(self.reference_evidence_weight + self.centroid_evidence_weight - 1.0) > 1e-6:
            raise ValueError(
                "search reference_evidence_weight and centroid_evidence_weight must sum to 1"
            )
        if self.max_candidate_speakers < self.top_k:
            raise ValueError("search.max_candidate_speakers cannot be smaller than top_k")
        return self


class IdentificationMetricProfile(StrictModel):
    similarity_threshold: float = Field(0.7, ge=-1, le=1)
    min_top1_top2_margin: float = Field(0.05, ge=0, le=2)


def _identification_profiles() -> dict[str, IdentificationMetricProfile]:
    return {
        "cosine": IdentificationMetricProfile(similarity_threshold=0.70, min_top1_top2_margin=0.05),
        "l2": IdentificationMetricProfile(similarity_threshold=0.613, min_top1_top2_margin=0.03),
        "hamming": IdentificationMetricProfile(
            similarity_threshold=0.70, min_top1_top2_margin=0.05
        ),
        "hybrid": IdentificationMetricProfile(similarity_threshold=0.82, min_top1_top2_margin=0.03),
    }


class IdentificationConfig(StrictModel):
    enabled: bool = True
    open_set: bool = True
    similarity_threshold: float = Field(0.7, ge=-1, le=1)
    min_top1_top2_margin: float = Field(0.05, ge=0, le=2)
    metric_profiles: dict[str, IdentificationMetricProfile] = Field(
        default_factory=_identification_profiles
    )

    @model_validator(mode="after")
    def validate_metric_profiles(self) -> "IdentificationConfig":
        missing = {"cosine", "l2", "hamming", "hybrid"} - set(self.metric_profiles)
        if missing:
            raise ValueError(
                "identification.metric_profiles is missing: " + ", ".join(sorted(missing))
            )
        return self

    def profile_for(self, metric: str) -> IdentificationMetricProfile:
        if metric == "cosine":
            return IdentificationMetricProfile(
                similarity_threshold=self.similarity_threshold,
                min_top1_top2_margin=self.min_top1_top2_margin,
            )
        return self.metric_profiles[metric]


class VerificationMetricProfile(StrictModel):
    similarity_threshold: float = Field(0.7, ge=-1, le=1)


def _verification_profiles() -> dict[str, VerificationMetricProfile]:
    return {
        "cosine": VerificationMetricProfile(similarity_threshold=0.70),
        "l2": VerificationMetricProfile(similarity_threshold=0.613),
        "hamming": VerificationMetricProfile(similarity_threshold=0.70),
        "hybrid": VerificationMetricProfile(similarity_threshold=0.82),
    }


class VerificationConfig(StrictModel):
    similarity_threshold: float = Field(0.7, ge=-1, le=1)
    metric_profiles: dict[str, VerificationMetricProfile] = Field(
        default_factory=_verification_profiles
    )

    @model_validator(mode="after")
    def validate_metric_profiles(self) -> "VerificationConfig":
        missing = {"cosine", "l2", "hamming", "hybrid"} - set(self.metric_profiles)
        if missing:
            raise ValueError(
                "verification.metric_profiles is missing: " + ", ".join(sorted(missing))
            )
        return self

    def threshold_for(self, metric: str) -> float:
        if metric == "cosine":
            return self.similarity_threshold
        return self.metric_profiles[metric].similarity_threshold


class EnrollmentConfig(StrictModel):
    aggregation: Literal["centroid", "multi_reference", "sub_center"] = "multi_reference"
    max_sub_centers: int = Field(3, ge=1, le=8)
    sub_center_split_threshold: float = Field(0.15, ge=0, le=1)
    min_total_speech_seconds: float = Field(20.0, gt=0)
    max_total_speech_seconds: float = Field(180.0, gt=0)
    spread_sampling: bool = True
    spread_window_seconds: float = Field(30.0, gt=0)
    spread_per_file_seconds: float = Field(12.0, gt=0)
    min_reference_speech_seconds: float = Field(2.0, gt=0)
    max_clipping_ratio: float = Field(0.05, ge=0, le=1)
    duration_saturation_seconds: float = Field(10.0, gt=0)
    activity_saturation_ratio: float = Field(0.30, gt=0, le=1)
    max_active_references: int = Field(32, ge=1)
    quality_selection_weight: float = Field(0.75, ge=0, le=1)
    diversity_selection_weight: float = Field(0.25, ge=0, le=1)
    store_reference_audio: bool = False
    gsm_use_channel_sides: bool = False
    gsm_extract_roles: list[str] = Field(default_factory=lambda: ["customer"])
    gsm_max_correlation: float = Field(0.95, ge=0, le=1)
    gsm_min_channel_energy: float = Field(1e-08, gt=0)
    gsm_customer_label: str = "customer"
    gsm_cc_label: str = "cc"
    # Hard filtering for speaker registration: when on, recordings shorter than
    # ``hard_filter_min_seconds`` are skipped and only the last
    # ``hard_filter_tail_seconds`` of every kept recording is analyzed, so
    # tele-secretary / robocall announcements that open a call are eliminated
    # and real human speech is targeted. Registration-only: analysis on full
    # files is unaffected.
    hard_filtering: bool = False
    hard_filter_min_seconds: float = Field(120.0, gt=0)
    hard_filter_tail_seconds: float = Field(60.0, gt=0)
    # Multi-speaker registration: when on, a single recording is diarized and
    # every detected speaker is enrolled under a recording-derived id
    # (``544111`` alone for one speaker, ``544111_s1``, ``544111_s2`` ... for
    # several). ``registration_split_analysis`` decides the analysis window
    # independently of the master ``hard_filtering`` toggle: ``tail`` reuses the
    # skip-short/tail-only window (tele-secretary-safe), ``full`` analyzes the
    # whole recording. Existing persona ids are reused (references appended)
    # when they were created for this recording.
    register_recordings_split: bool = False
    registration_split_analysis: Literal["tail", "full"] = "tail"
    registration_max_personas: int = Field(4, ge=1)
    registration_min_persona_speech_seconds: float = Field(2.0, gt=0)
    registration_id_suffix: str = "_s"

    @model_validator(mode="after")
    def validate_speech_duration_range(self) -> "EnrollmentConfig":
        if self.min_total_speech_seconds > self.max_total_speech_seconds:
            raise ValueError("min_total_speech_seconds cannot exceed max_total_speech_seconds")
        if abs(self.quality_selection_weight + self.diversity_selection_weight - 1.0) > 1e-6:
            raise ValueError(
                "enrollment quality_selection_weight and diversity_selection_weight must sum to 1"
            )
        if self.hard_filter_min_seconds < self.hard_filter_tail_seconds:
            raise ValueError(
                "enrollment.hard_filter_min_seconds cannot be below hard_filter_tail_seconds"
            )
        if not self.registration_id_suffix:
            raise ValueError("enrollment.registration_id_suffix cannot be empty")
        return self

    def effective_audio_config(self, audio: AudioConfig) -> AudioConfig:
        """Return the :class:`AudioConfig` the enrollment pipeline should use.

        With hard filtering disabled the shared audio config is returned
        unchanged; when enabled a copy enforces the skip-short-and-read-the-tail
        behavior without mutating the analysis-side configuration.
        """
        if not self.hard_filtering:
            return audio
        return audio.model_copy(
            update={
                "min_file_duration_seconds": max(
                    audio.min_file_duration_seconds, self.hard_filter_min_seconds
                ),
                "analysis_window_origin": "tail",
                "analysis_window_seconds": self.hard_filter_tail_seconds,
            }
        )

    def registration_audio_config(self, audio: AudioConfig) -> AudioConfig:
        """Return the :class:`AudioConfig` for multi-speaker recording registration.

        ``registration_split_analysis='tail'`` enforces the same skip-short /
        read-the-tail window as hard filtering (independently of the master
        ``hard_filtering`` toggle), so tele-secretary announcements opening a
        call are excluded; ``'full'`` analyzes the entire recording under the
        base audio pre-flight rules.
        """
        if self.registration_split_analysis == "full":
            return audio
        return audio.model_copy(
            update={
                "min_file_duration_seconds": max(
                    audio.min_file_duration_seconds, self.hard_filter_min_seconds
                ),
                "analysis_window_origin": "tail",
                "analysis_window_seconds": self.hard_filter_tail_seconds,
            }
        )


class SpeakerManagementConfig(StrictModel):
    """Duplicate detection policy for the speaker catalog (supports merging)."""

    dedup_enabled: bool = True
    duplicate_score_threshold: float = Field(
        0.95, ge=0, le=1, description="Auto-merge pair similarity (hard threshold)"
    )
    suggestion_score_threshold: float = Field(
        0.80,
        ge=0,
        le=1,
        description="Pairs at/above this similarity are shown as merge suggestions",
    )
    dedup_metric: Literal["auto", "cosine", "l2", "hamming", "hybrid"] = "auto"
    dedup_top_k: int = Field(20, ge=1)

    @model_validator(mode="after")
    def validate_thresholds(self) -> "SpeakerManagementConfig":
        if self.suggestion_score_threshold > self.duplicate_score_threshold:
            raise ValueError(
                "speaker_management.suggestion_score_threshold cannot exceed "
                "duplicate_score_threshold"
            )
        return self


class BenchmarkConfig(StrictModel):
    enabled: bool = False
    warmup_runs: int = Field(
        5, ge=0, description="Legacy CLI warmup; dashboard-driven runs force 0"
    )
    test_runs: int = Field(
        100,
        ge=1,
        description="Deprecated: kept for config compatibility; every manifest row runs once",
    )
    models: list[str] = Field(default_factory=lambda: ["redimnet2_b2", "campplus", "ecapa"])
    history_directory: Path = Path("reports/benchmark-history")


class ApiConfig(StrictModel):
    max_upload_bytes: int = Field(50 * 1024 * 1024, gt=0)
    expose_embeddings: bool = False
    allow_local_file_dialog: bool = True
    allowed_data_roots: list[Path] = Field(default_factory=lambda: [Path("data")])
    playback_ttl_seconds: int = Field(1800, gt=0)
    cors_origins: list[str] = Field(default_factory=list)
    rate_limit_requests: int = Field(0, ge=0)
    rate_limit_window_seconds: float = Field(60.0, gt=0)
    auth_required: bool = False
    auth_token_env: str = "SESATLAS_API_TOKEN"
    # Where native inference runs. "subprocess" isolates every analysis call in
    # a supervised child process so a segfault / CUDA abort in the native stack
    # can never take the API worker down; "inline" runs in-process (tests, or an
    # explicit opt-out for environments that cannot spawn children).
    inference_executor: Literal["subprocess", "inline"] = "subprocess"
    # Wall-clock budget for one isolated inference call before the child is
    # killed and the request answered with 504.
    inference_timeout_seconds: float = Field(600, gt=0)
    # Native thread ceiling (OpenMP/OpenBLAS/MKL) for the API process and its
    # inference children. None auto-detects the container CPU budget, so the run
    # command needs no worker/thread argument. An explicit value is enforced on
    # every inference child; the API process itself applies the detected budget
    # before NumPy loads (see `api/__init__.py`).
    thread_budget: int | None = Field(None, ge=1)


class LoggingConfig(StrictModel):
    save_intermediate_results: bool = False
    save_embeddings: bool = False


class ApplicationConfig(StrictModel):
    app: AppConfig = Field(default_factory=lambda: AppConfig())
    paths: PathsConfig = Field(default_factory=lambda: PathsConfig())
    audio: AudioConfig = Field(default_factory=lambda: AudioConfig())
    vad: VadConfig = Field(default_factory=lambda: VadConfig())
    diarization: DiarizationConfig = Field(default_factory=lambda: DiarizationConfig())
    embedding: EmbeddingConfig = Field(default_factory=lambda: EmbeddingConfig())
    emotion: EmotionConfig = Field(default_factory=lambda: EmotionConfig())
    stt: STTConfig = Field(default_factory=lambda: STTConfig())
    search: SearchConfig = Field(default_factory=lambda: SearchConfig())
    identification: IdentificationConfig = Field(default_factory=lambda: IdentificationConfig())
    verification: VerificationConfig = Field(default_factory=lambda: VerificationConfig())
    enrollment: EnrollmentConfig = Field(default_factory=lambda: EnrollmentConfig())
    speaker_management: SpeakerManagementConfig = Field(
        default_factory=lambda: SpeakerManagementConfig()
    )
    benchmark: BenchmarkConfig = Field(default_factory=lambda: BenchmarkConfig())
    api: ApiConfig = Field(default_factory=lambda: ApiConfig())
    logging: LoggingConfig = Field(default_factory=lambda: LoggingConfig())

    @model_validator(mode="after")
    def validate_vad_sample_rate(self) -> "ApplicationConfig":
        if (
            self.vad.enabled
            and self.vad.provider == "silero"
            and self.audio.target_sample_rate
            not in {
                8_000,
                16_000,
            }
        ):
            raise ValueError(
                "audio.target_sample_rate must be 8000 or 16000 when vad.provider is silero"
            )
        return self


def extract_extraction_config(config: ApplicationConfig) -> dict[str, Any]:
    """Extract critical parameters that directly affect embedding output."""
    extracted: dict[str, Any] = {
        "window_seconds": config.embedding.window_seconds,
        "window_hop_seconds": config.embedding.window_hop_seconds,
        "max_query_windows": config.embedding.max_query_windows,
        "min_segment_seconds": config.embedding.min_segment_seconds,
        "target_sample_rate": config.audio.target_sample_rate,
        "channel_mode": config.audio.channel_mode,
        "vad_threshold": config.vad.threshold,
        "vad_min_speech_duration_ms": config.vad.min_speech_duration_ms,
        "vad_min_silence_duration_ms": config.vad.min_silence_duration_ms,
    }
    # Only embedding-affecting audio options; defaults (full/mean) are omitted so
    # profiles enrolled under the previous behavior do not mismatch spuriously.
    # Hard filtering is registration-side but changes which audio reaches the
    # embedder (only the tail), so it claims the window here.
    if config.enrollment.hard_filtering:
        extracted["analysis_window_origin"] = "tail"
        extracted["analysis_window_seconds"] = config.enrollment.hard_filter_tail_seconds
    elif config.audio.analysis_window_origin != "full":
        extracted["analysis_window_origin"] = config.audio.analysis_window_origin
        extracted["analysis_window_seconds"] = config.audio.analysis_window_seconds
    if config.audio.mono_merge != "mean":
        extracted["mono_merge"] = config.audio.mono_merge
        extracted["merge_window_seconds"] = config.audio.merge_window_seconds
    return extracted


def compute_fingerprint(config_dict: dict[str, Any]) -> str:
    """Compute a deterministic fingerprint of a config dict using SHA-256.

    The built-in ``hash()`` is salted per process (PYTHONHASHSEED), so values
    persisted by one server process could never be reproduced by the next; a
    content hash keeps the fingerprint stable across restarts.
    """
    serialized = json.dumps(config_dict, sort_keys=True, ensure_ascii=False)
    return sha256(serialized.encode("utf-8")).hexdigest()[:16]


def compare_configs(
    stored: dict[str, Any] | None,
    current: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Compare stored config with current. Returns (match, list of mismatched param names)."""
    if stored is None:
        return True, []
    mismatched = []
    for key, current_value in current.items():
        stored_value = stored.get(key)
        if stored_value != current_value:
            mismatched.append(key)
    return len(mismatched) == 0, mismatched
