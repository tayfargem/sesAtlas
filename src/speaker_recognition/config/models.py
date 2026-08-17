from enum import StrEnum
from pathlib import Path
from typing import Literal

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


class AppConfig(StrictModel):
    mode: AppMode = AppMode.identify
    device: DevicePreference = "auto"


class PathsConfig(StrictModel):
    database: Path = Path("data/database/speakers.db")
    index: Path = Path("data/indexes/speakers.faiss")
    models: Path = Path("models")
    enrollment: Path = Path("data/enrollment")


class AudioConfig(StrictModel):
    target_sample_rate: int = Field(16000, gt=0)
    channel_mode: Literal["auto", "mono", "split_channels"] = "auto"
    prefer_channel_separation: bool = True
    max_duration_seconds: float = Field(25.0, gt=0)
    over_duration_policy: Literal["reject", "truncate"] = "reject"


class VadConfig(StrictModel):
    enabled: bool = True
    provider: Literal["silero", "fake"] = "silero"
    threshold: float = Field(0.5, ge=0, le=1)
    min_speech_duration_ms: int = Field(250, ge=0)
    min_silence_duration_ms: int = Field(100, ge=0)


class DiarizationConfig(StrictModel):
    enabled: bool = False
    provider: Literal["sherpa_onnx", "fake"] = "sherpa_onnx"
    expected_speakers: int | None = Field(None, ge=1)
    min_speakers: int = Field(1, ge=1)
    max_speakers: int = Field(4, ge=1)
    overlap_detection: bool = False
    clustering_threshold: float = Field(0.5, gt=0, lt=1)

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


class FaissConfig(StrictModel):
    index_type: Literal["flat_ip"] = "flat_ip"
    use_gpu: bool = False


class SearchConfig(StrictModel):
    enabled: bool = True
    backend: Literal["numpy", "faiss"] = "faiss"
    metric: Literal["cosine"] = "cosine"
    top_k: int = Field(5, ge=1)
    on_mismatch: Literal["fail", "rebuild"] = "fail"
    faiss: FaissConfig = Field(default_factory=FaissConfig)


class IdentificationConfig(StrictModel):
    enabled: bool = True
    open_set: bool = True
    similarity_threshold: float = Field(0.7, ge=-1, le=1)
    min_top1_top2_margin: float = Field(0.05, ge=0, le=2)


class VerificationConfig(StrictModel):
    similarity_threshold: float = Field(0.7, ge=-1, le=1)


class EnrollmentConfig(StrictModel):
    aggregation: Literal["centroid"] = "centroid"
    min_total_speech_seconds: float = Field(20.0, gt=0)
    max_total_speech_seconds: float = Field(300.0, gt=0)
    store_reference_audio: bool = False

    @model_validator(mode="after")
    def validate_speech_duration_range(self) -> "EnrollmentConfig":
        if self.min_total_speech_seconds > self.max_total_speech_seconds:
            raise ValueError("min_total_speech_seconds cannot exceed max_total_speech_seconds")
        return self


class BenchmarkConfig(StrictModel):
    enabled: bool = False
    warmup_runs: int = Field(5, ge=0)
    test_runs: int = Field(100, ge=1)
    models: list[str] = Field(default_factory=lambda: ["redimnet2_b2", "campplus", "ecapa"])
    history_directory: Path = Path("reports/benchmark-history")


class ApiConfig(StrictModel):
    max_upload_bytes: int = Field(50 * 1024 * 1024, gt=0)
    expose_embeddings: bool = False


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
    search: SearchConfig = Field(default_factory=lambda: SearchConfig())
    identification: IdentificationConfig = Field(default_factory=lambda: IdentificationConfig())
    verification: VerificationConfig = Field(default_factory=lambda: VerificationConfig())
    enrollment: EnrollmentConfig = Field(default_factory=lambda: EnrollmentConfig())
    benchmark: BenchmarkConfig = Field(default_factory=lambda: BenchmarkConfig())
    api: ApiConfig = Field(default_factory=lambda: ApiConfig())
    logging: LoggingConfig = Field(default_factory=lambda: LoggingConfig())
