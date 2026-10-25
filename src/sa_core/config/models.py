"""Configuration sections shared by every SesAtlas engine.

These models describe resources that are not owned by a single engine: the
application mode, filesystem paths, the audio contract, the VAD and
diarization backends. Engine-specific sections live
next to their engine and are assembled into `ApplicationConfig` by the host
layer, so the YAML keys under `config/*.yaml` stay unchanged.
"""

from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sa_core.utils.device import DevicePreference


class StrictModel(BaseModel):
    # Frozen, so an assembled configuration is immutable in process: the only
    # way to change the running app is `state.apply`, which validates a whole
    # new tree and swaps it atomically under the service lock. Before this,
    # immutability was a convention enforced by nothing — any holder of a
    # config reference could assign into the shared tree mid-request.
    model_config = ConfigDict(extra="forbid", frozen=True)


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
    # Generated report artifacts (GSM analysis CSVs, benchmark history).
    reports: Path = Path("reports")
    # Append-only JSONL trail of identity decisions (who matched whom, when,
    # with which score and threshold); see sa_app/api/decision_audit.py.
    decision_audit: Path = Path("data/audit/decisions.jsonl")
    # Staging area for imported files (browser upload or fetched URL). Registered
    # as a folder data source so imported audio is analysable through the ordinary
    # source pipeline; see sa_app/audio_import.py.
    imports: Path = Path("data/imports")


class AudioConfig(StrictModel):
    target_sample_rate: int = Field(16000, gt=0)
    channel_mode: Literal["auto", "mono", "split_channels"] = "auto"
    prefer_channel_separation: bool = True
    max_duration_seconds: float = Field(300.0, gt=0)
    over_duration_policy: Literal["reject", "truncate"] = "reject"
    analysis_window_origin: Literal["full", "head", "tail"] = "full"
    analysis_window_seconds: float | None = Field(None, ge=0)
    mono_merge: Literal["mean", "energy_select"] = "mean"
    merge_window_seconds: float = Field(1.0, gt=0)
    normalization: Literal["peak", "full_peak", "soft_clip", "none"] = "peak"
    # How an imported file the analysis path cannot read is normalised. libsndfile
    # covers WAV/FLAC/MP3/OGG but not AAC-in-MP4 or WebM; "ffmpeg" transcodes those
    # once at import time so the analysis path stays dependency-free.
    transcoder: Literal["sndfile", "ffmpeg"] = "sndfile"
    # Schema defaults stay permissive (no gates): operational policy lives in
    # config/base.yaml (60s / 3MiB there). Pinned by
    # test_audio_model_defaults_are_conservative.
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
    #: Selectable VAD backend. ``firered`` (FireRedVAD), ``silero`` and ``ten``
    #: (TEN VAD) are wired up; ``pyannote`` and ``webrtc`` are selectable placeholders
    #: that raise an actionable error when chosen (see ``sa_core/vad/__init__.py`` and
    #: ``docs/engines/vad.md``); ``fake`` is the dependency-free
    #: pass-through used by the demo profile and tests.
    provider: Literal["firered", "silero", "ten", "pyannote", "webrtc", "fake"] = "firered"
    threshold: float = Field(0.5, ge=0, le=1)
    min_speech_duration_ms: int = Field(250, ge=0)
    min_silence_duration_ms: int = Field(100, ge=0)
    # Directory holding the FireRedVAD non-streaming snapshot (cmvn.ark +
    # model.pth.tar). Populated by scripts/download_models.py fireredvad; the
    # Silero/TEN/placeholder/fake providers ignore it.
    model_dir: Path = Path("models/fireredvad/VAD")
    # FireRedVAD postprocessing smoothing window, in 10 ms frames.
    smooth_window_size: int = Field(5, ge=1)
    robustness: VadRobustnessConfig = Field(default_factory=VadRobustnessConfig)


class DiarizationConfig(StrictModel):
    enabled: bool = False
    provider: Literal["sherpa_onnx", "pyannote", "nemo", "fake"] = "sherpa_onnx"
    expected_speakers: int | None = Field(None, ge=1)
    min_speakers: int = Field(1, ge=1)
    max_speakers: int = Field(4, ge=1)
    overlap_detection: bool = False
    clustering_threshold: float = Field(0.5, gt=0, lt=1)
    min_duration_on: float = Field(0.3, ge=0.0)
    min_duration_off: float = Field(0.5, ge=0.0)
    min_cluster_duration: float = Field(0.5, ge=0.0)
    # 0 = unlimited. Streams longer than this bound fall back to VAD-only
    # segmentation (no diarization) so an unbounded full-file diarization pass
    # (the heaviest native step) can be capped.
    max_stream_seconds: float = Field(0, ge=0)
    model: str | None = None
    hf_token: str | None = None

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


class LoggingConfig(StrictModel):
    """Deprecated placeholder kept only so saved configurations still load.

    Both switches are inert: nothing in the application reads them. The section
    is absent from the shipped profiles and is removed from saved state the next
    time the admin screen writes it.
    """

    save_intermediate_results: bool = False
    save_embeddings: bool = False
