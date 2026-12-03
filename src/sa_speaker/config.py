"""Configuration sections owned by the speaker engine.

The YAML keys under `embedding:`, `search:`, `identification:`,
`verification:`, `enrollment:` and `speaker_management:` in `config/*.yaml` are
unchanged; only the owning module moves, so the host layer can assemble
`ApplicationConfig` from the engine sections.
"""

import json
import warnings
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import Field, model_validator

from sa_core.config.models import (
    AudioConfig,
    DiarizationConfig,
    PathsConfig,
    StrictModel,
    VadConfig,
)
from sa_core.utils.device import DevicePreference
from sa_core.utils.speaker_tags import ROBOT_SPEAKER_ID


class EmbeddingConfig(StrictModel):
    provider: Literal["redimnet2", "campplus", "ecapa", "fake", "fusion"] = "campplus"
    model: str = "campplus_cn_common"
    device: DevicePreference = "auto"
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


class ScoreFusionConfig(StrictModel):
    enabled: bool = False
    method: Literal["weighted_mean", "logistic", "min", "max"] = "weighted_mean"
    models: list[str] = Field(default_factory=lambda: ["campplus", "redimnet2"])
    weights: dict[str, float] = Field(default_factory=lambda: {"campplus": 0.5, "redimnet2": 0.5})
    logistic_intercept: float = Field(0.0, description="Intercept beta_0 for logistic fusion")
    logistic_coefficients: dict[str, float] = Field(
        default_factory=dict, description="Coefficients beta_m for logistic fusion"
    )

    @model_validator(mode="after")
    def validate_fusion_models(self) -> "ScoreFusionConfig":
        if not self.models:
            raise ValueError("fusion.models cannot be empty")
        valid_providers = {"campplus", "redimnet2", "ecapa", "fake"}
        for m in self.models:
            if m not in valid_providers:
                raise ValueError(
                    f"Unknown fusion model: {m!r}. Expected one of {sorted(valid_providers)}"
                )
        if self.method == "weighted_mean":
            if not self.weights or set(self.weights.keys()) != set(self.models):
                equal_w = round(1.0 / len(self.models), 6)
                assigned_weights = {m: equal_w for m in self.models}
                first_model = self.models[0]
                assigned_weights[first_model] += round(1.0 - sum(assigned_weights.values()), 6)
                object.__setattr__(self, "weights", assigned_weights)
            else:
                total_w = sum(self.weights.values())
                if abs(total_w - 1.0) > 1e-4:
                    raise ValueError(f"fusion.weights must sum to 1.0, got {total_w}")
        return self


class FaissConfig(StrictModel):
    index_type: Literal["flat_ip", "ivf_flat", "hnsw"] = "flat_ip"
    use_gpu: bool = False
    nlist: int = Field(
        64,
        ge=1,
        description=(
            "IVF cluster count for approximate indices; rule of thumb is "
            "sqrt(N)..4*sqrt(N) for N indexed vectors, so 64 suits catalogs up "
            "to roughly 10k vectors — grow it with the catalog. Exact flat_ip "
            "search is unaffected"
        ),
    )
    nprobe: int = Field(
        4,
        ge=1,
        description="IVF clusters probed per query; higher improves recall at latency cost",
    )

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
            metric: SigmoidCalibrationProfile() for metric in ("cosine", "hamming", "hybrid")
        }
    )

    @model_validator(mode="after")
    def validate_metric_profiles(self) -> "ScoreCalibrationConfig":
        missing = {"cosine", "hamming", "hybrid"} - set(self.metric_profiles)
        if missing:
            raise ValueError(
                "search.score_calibration.metric_profiles is missing: " + ", ".join(sorted(missing))
            )
        return self

    def for_metric(self, metric: str) -> SigmoidCalibrationProfile:
        profile = self.metric_profiles.get(metric, SigmoidCalibrationProfile())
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


MatchingMetric = Literal["cosine", "hamming", "hybrid"]
L2Transform = Literal["linear", "exponential", "squared"]


class SearchConfig(StrictModel):
    enabled: bool = True
    backend: Literal["numpy", "faiss"] = "faiss"
    metric: MatchingMetric = "hybrid"
    # Distance-to-similarity mapping for the L2 scorer (`metric_scores` with
    # metric="l2"), which the multi-metric analysis comparison still scores and
    # displays even though `search.metric` no longer selects l2 for a run.
    # The key also stays in the schema for compatibility: configurations saved
    # by earlier versions (profiles, .gui-local.json, --set overrides) set it,
    # and StrictModel forbids unknown keys, so removing it stopped those files
    # loading rather than silencing a dead option.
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
    similarity_threshold: float = Field(0.70, ge=-1, le=1)
    min_top1_top2_margin: float = Field(0.05, ge=0, le=2)


def _identification_profiles() -> dict[str, IdentificationMetricProfile]:
    # Deliberately NOT the verification-calibrated values: open-set
    # identification compares a query against the whole catalog, so the
    # pairwise 1% FAR operating point multiplies across candidates. A
    # benchmark sweep on the VoxForge Turkish catalog (40 speakers) showed
    # the calibrated hybrid threshold 0.73 triples the false-identification
    # rate (8.5% -> 15.1%) for +1.8pp known recall, and the curve is flat
    # from 0.80 to 0.82. These values stay at the catalog-scale operating
    # point until identification is recalibrated on target-domain trials.
    # See docs/engines/identification-and-verification.md.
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
    similarity_threshold: float = Field(0.70, ge=-1, le=1)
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

    @model_validator(mode="after")
    def warn_shadowed_cosine_profile(self) -> "IdentificationConfig":
        """Load-time warning for the cosine profile trap (ISSUES S1-5).

        ``profile_for("cosine")`` reads the top-level fields, never the
        ``metric_profiles["cosine"]`` entry, so an explicitly tuned cosine
        profile is silently ignored — a likely operator support ticket. Warn
        when the profile mapping was provided in the loaded document with a
        tuned cosine entry that disagrees with the effective top-level values;
        the entry only matters for the other metrics.
        """
        cosine = self.metric_profiles["cosine"]
        tuned = {"similarity_threshold", "min_top1_top2_margin"} & cosine.model_fields_set
        explicit = "metric_profiles" in self.model_fields_set
        if (
            explicit
            and tuned
            and (
                cosine.similarity_threshold != self.similarity_threshold
                or cosine.min_top1_top2_margin != self.min_top1_top2_margin
            )
        ):
            warnings.warn(
                "identification.metric_profiles.cosine is ignored for the cosine "
                "metric: cosine reads the top-level identification.similarity_threshold "
                "and identification.min_top1_top2_margin. Tune those; the profile "
                "entry only applies to l2, hamming and hybrid.",
                stacklevel=2,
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
    similarity_threshold: float = Field(0.54, ge=-1, le=1)


def _verification_profiles() -> dict[str, VerificationMetricProfile]:
    # Calibrated on the VoxForge Turkish trials (312 same / 320 different
    # pairs, campplus_3dspeaker_16k) at a 1% target FAR — the pairwise
    # surface verification actually operates on. Identification keeps
    # separate, higher thresholds; see _identification_profiles.
    return {
        "cosine": VerificationMetricProfile(similarity_threshold=0.54),
        "l2": VerificationMetricProfile(similarity_threshold=0.52),
        "hamming": VerificationMetricProfile(similarity_threshold=0.685),
        "hybrid": VerificationMetricProfile(similarity_threshold=0.73),
    }


class VerificationConfig(StrictModel):
    similarity_threshold: float = Field(0.54, ge=-1, le=1)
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

    @model_validator(mode="after")
    def warn_shadowed_cosine_profile(self) -> "VerificationConfig":
        """Same trap as :meth:`IdentificationConfig.warn_shadowed_cosine_profile`:
        ``threshold_for("cosine")`` reads the top-level field."""
        cosine = self.metric_profiles["cosine"]
        explicit = "metric_profiles" in self.model_fields_set
        if (
            explicit
            and "similarity_threshold" in cosine.model_fields_set
            and cosine.similarity_threshold != self.similarity_threshold
        ):
            warnings.warn(
                "verification.metric_profiles.cosine is ignored for the cosine "
                "metric: cosine reads the top-level verification.similarity_threshold. "
                "Tune that; the profile entry only applies to l2, hamming and hybrid.",
                stacklevel=2,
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
    # Deprecated no-op: enrolment no longer copies audio into the store.
    # References carry their source path and speech segments instead, and
    # playback reads the original file. The key stays in the schema so saved
    # configurations (profiles, .gui-local.json, --set overrides) keep loading.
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
    # Re-registering a recording anchors each new diarized cluster to the
    # stored voice of an existing persona before its id is reused; duration
    # rank alone would merge two people when a rerun's clustering re-orders
    # them. This is the minimum cosine similarity between the new cluster
    # centroid and the stored persona voice for the id to be reused; below it
    # the cluster registers under the next free persona id instead.
    registration_rerun_match_threshold: float = Field(0.6, ge=-1, le=1)
    # Owner-anchored layout (`folderLayout: owner`): a first-level folder names
    # one owner, but its recordings may hold other parties too (a phone call).
    # Each recording is diarized, persona voiceprints are clustered *across* the
    # folder, and the cluster present in the most recordings is the owner — the
    # constant party by definition of the folder. This is the cosine similarity
    # at which two persona voiceprints join the same cluster.
    owner_cluster_similarity: float = Field(0.5, ge=-1, le=1)
    workers: int = Field(
        4,
        ge=1,
        le=32,
        description="Parallel worker threads for per-file/per-speaker enrollment preprocessing",
    )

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
    # Deprecated no-op: the duplicate scan always scores with ``search.metric``.
    # The thresholds above are single numbers rather than per-metric profiles, so
    # scoring them on a different metric's scale silently compares 0.95 against
    # the wrong distribution. The key stays in the schema so saved configurations
    # (profiles, .gui-local.json, --set overrides) keep loading.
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

    @model_validator(mode="after")
    def warn_ignored_dedup_metric(self) -> "SpeakerManagementConfig":
        """Load-time warning for the dedup metric override (dead control).

        ``duplicate_score_threshold`` and ``suggestion_score_threshold`` are
        single values, not per-metric profiles like
        ``identification.metric_profiles``. Scoring the duplicate scan on a
        metric other than the one the thresholds were tuned against compares
        them against the wrong score distribution, so the override is ignored
        and the scan follows ``search.metric``.
        """
        if self.dedup_metric != "auto":
            warnings.warn(
                "speaker_management.dedup_metric is ignored: the duplicate scan "
                "always scores with search.metric, because duplicate_score_threshold "
                "and suggestion_score_threshold are single values rather than "
                "per-metric profiles. Change search.metric instead.",
                stacklevel=2,
            )
        return self


class ChannelRoleConfig(StrictModel):
    """IVR-based stereo channel role detection settings.

    Identifies which stereo channel carries our side (dynamic TTS IVR
    announcement + agent) versus the customer by scoring sliding windows from
    the un-trimmed head of each channel against reference embeddings of the IVR
    voice (the enrolled ``ROBOT`` profile or a directory of IVR voice clips).

    Note: when a call is transferred or forwarded mid-call, stereo channels may
    swap or mix; this detector determines the initial (pre-transfer) channel
    assignment from the call head.
    """

    enabled: bool = False
    reference_speaker_id: str = ROBOT_SPEAKER_ID
    references_dir: Path | None = None
    head_seconds: float = Field(30.0, gt=0)
    min_speech_seconds: float = Field(1.0, gt=0)
    window_seconds: float = Field(3.0, gt=0)
    window_hop_seconds: float = Field(1.5, gt=0)
    max_windows: int = Field(12, ge=1)
    min_score: float = Field(0.55, ge=-1.0, le=1.0)
    min_margin: float = Field(0.10, ge=0.0, le=2.0)
    echo_attenuation_db: float = Field(15.0, ge=0.0, le=60.0)

    @model_validator(mode="after")
    def validate_windowing(self) -> "ChannelRoleConfig":
        if self.window_hop_seconds > self.window_seconds:
            raise ValueError("channel_role.window_hop_seconds cannot exceed window_seconds")
        if self.min_speech_seconds > self.head_seconds:
            raise ValueError("channel_role.min_speech_seconds cannot exceed head_seconds")
        return self


class SpeakerSettings(Protocol):
    """The configuration surface the speaker engine reads.

    Structural, so the engine accepts `ApplicationConfig` and any object that
    carries the same sections (tests, benchmark profiles) without importing the
    host layer that assembles them. The members are read-only properties
    because every settings tree is frozen: nothing may write into a tree
    someone else holds, and a settable-variable protocol would admit exactly
    that.
    """

    @property
    def audio(self) -> AudioConfig: ...

    @property
    def vad(self) -> VadConfig: ...

    @property
    def diarization(self) -> DiarizationConfig: ...

    @property
    def embedding(self) -> EmbeddingConfig: ...

    @property
    def fusion(self) -> ScoreFusionConfig: ...

    @property
    def search(self) -> SearchConfig: ...

    @property
    def identification(self) -> IdentificationConfig: ...

    @property
    def verification(self) -> VerificationConfig: ...

    @property
    def enrollment(self) -> EnrollmentConfig: ...

    @property
    def speaker_management(self) -> SpeakerManagementConfig: ...

    @property
    def channel_role(self) -> ChannelRoleConfig: ...

    @property
    def paths(self) -> PathsConfig: ...


def copy_settings(config: SpeakerSettings, update: dict[str, Any]) -> SpeakerSettings:
    """Derive a new settings tree from ``config`` with ``update`` overlaid.

    The trees are frozen (``StrictModel``), so every derivation the engine
    makes — the saturation the search stage inherits from enrollment, the
    calibrated thresholds — happens as a copy, never as a write into the tree
    the caller holds. ``model_copy`` is a pydantic concern the structural
    protocol does not name, which is the single localized ``ignore`` below.
    """
    return config.model_copy(update=update)  # type: ignore[attr-defined]


def extract_extraction_config(config: SpeakerSettings) -> dict[str, Any]:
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
