"""The aggregate `ApplicationConfig` plus the host-owned configuration sections.

The shared sections (paths, audio, VAD, diarization, logging, app mode) live in
`sa_core.config.models`, the speaker sections in `sa_speaker.config`, the
emotion section in `sa_emotion.config` and the speech-to-text section in
`sa_stt.config`. What is left here is what the host layer owns: the benchmark
and API sections, the aggregate itself, and the fingerprint helpers.
`ApplicationConfig` assembles every section with the same field names and
defaults as before, so `config/*.yaml` is unchanged. The host layer replaces
this module with `sa_app/config/assembly.py` in the next split phase.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from sa_core.config.models import (
    AppConfig,
    AudioConfig,
    DiarizationConfig,
    LoggingConfig,
    PathsConfig,
    StrictModel,
    VadConfig,
)
from sa_core.config.models import (
    AppMode as AppMode,
)
from sa_core.config.models import (
    VadRobustnessConfig as VadRobustnessConfig,
)
from sa_emotion.config import EmotionConfig as EmotionConfig
from sa_speaker.config import (
    EmbeddingConfig as EmbeddingConfig,
)
from sa_speaker.config import (
    EnrollmentConfig as EnrollmentConfig,
)
from sa_speaker.config import (
    IdentificationConfig as IdentificationConfig,
)
from sa_speaker.config import (
    IdentificationMetricProfile as IdentificationMetricProfile,
)
from sa_speaker.config import (
    SearchConfig as SearchConfig,
)
from sa_speaker.config import (
    SpeakerManagementConfig as SpeakerManagementConfig,
)
from sa_speaker.config import (
    VerificationConfig as VerificationConfig,
)
from sa_speaker.config import (
    VerificationMetricProfile as VerificationMetricProfile,
)
from sa_speaker.config import (
    compare_configs as compare_configs,
)
from sa_speaker.config import (
    compute_fingerprint as compute_fingerprint,
)
from sa_speaker.config import (
    extract_extraction_config as extract_extraction_config,
)
from sa_stt.config import STTConfig as STTConfig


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
