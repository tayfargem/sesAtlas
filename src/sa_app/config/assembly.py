"""Assembly of `ApplicationConfig` from the section each package owns.

`sa_core` owns the shared sections (app mode, paths, audio, VAD, diarization,
logging), `sa_speaker` the catalog and matching sections, `sa_emotion` the
emotion section and `sa_stt` the speech-to-text section. This module is the one
place that knows all of them and puts them together, so no engine has to import
the whole schema.

The YAML keys under `config/*.yaml` are unchanged: same field names, same
defaults, same validation, same fingerprint.
"""

from pathlib import Path
from typing import Any, Literal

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
from sa_emotion.config import EmotionConfig
from sa_speaker.config import (
    ChannelRoleConfig,
    EmbeddingConfig,
    EnrollmentConfig,
    IdentificationConfig,
    ScoreFusionConfig,
    SearchConfig,
    SpeakerManagementConfig,
    VerificationConfig,
)
from sa_stt.config import STTConfig
from sa_tts.config import TTSConfig


class BenchmarkConfig(StrictModel):
    enabled: bool = True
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
    # Hard cap on concurrently retained playback entries so unauthenticated
    # clients cannot fill the temp filesystem; the least recently inserted
    # entry is evicted to make room.
    playback_max_entries: int = Field(64, ge=1)
    cors_origins: list[str] = Field(default_factory=list)
    rate_limit_requests: int = Field(0, ge=0)
    rate_limit_window_seconds: float = Field(60.0, gt=0)
    rate_limit_max_clients: int = Field(
        10_000,
        ge=1,
        description="Cap on per-IP rate-limit windows; least recently active client drops first",
    )
    auth_required: bool = False
    auth_token_env: str = "SESATLAS_API_TOKEN"
    # Import feature (Settings -> Import): a browser-uploaded file or a fetched URL
    # is staged as a real file so the existing analyse/enrol pipeline can read it.
    import_enabled: bool = True
    # Fetching a user-supplied URL is an SSRF vector, so the resolved host must not
    # be loopback, private, link-local or a cloud metadata address; it is on by
    # default and can be turned off to refuse those requests entirely.
    import_url_enabled: bool = True
    import_url_max_duration_seconds: float = Field(900.0, gt=0)
    import_url_timeout_seconds: float = Field(120.0, gt=0)
    # Staged imports are ordinary files on disk, so a retention sweep keeps a
    # long-running instance from accumulating them without bound.
    import_retention_hours: float = Field(72.0, ge=0)
    # An operator may point paths.imports outside api.allowed_data_roots; doing so
    # would otherwise stage a file the analyse pipeline then refuses to resolve,
    # so the import path re-checks the root allowlist itself.
    import_requires_allowed_root: bool = True
    # Durable per-decision audit trail (who matched whom, when, with which
    # score and threshold) under paths.decision_audit. Toggleable without a
    # restart via /v1/config/apply.
    decision_audit: bool = True
    # Retention for durable job history in jobs.db: once more than this many
    # jobs have finished (completed/failed/cancelled), the oldest are deleted
    # so the file stays bounded. 0 keeps everything.
    job_history_retention: int = Field(500, ge=0)
    # Where native inference runs. "subprocess" isolates every analysis call in
    # a supervised child process so a segfault / CUDA abort in the native stack
    # can never take the API worker down; "inline" runs in-process (tests, or an
    # explicit opt-out for environments that cannot spawn children).
    inference_executor: Literal["subprocess", "inline"] = "subprocess"
    # Wall-clock budget for one isolated inference call before the child is
    # killed and the request answered with 504.
    inference_timeout_seconds: float = Field(600, gt=0)
    # A warm inference child holds the models in memory between requests; after
    # this many idle seconds it is recycled so resident memory stays bounded.
    inference_worker_idle_seconds: float = Field(900, gt=0)
    # How many warm inference children may serve requests at once. One-shot
    # jobs (analysis, TTS, STT) check out a child each, so this bounds true
    # parallel execution (and the model memory resident per child).
    inference_workers: int = Field(4, ge=1)
    # Cap on concurrently running shared one-shot jobs; beyond this a new
    # one-shot job is refused with 429 instead of queueing unboundedly.
    max_concurrent_jobs: int = Field(8, ge=1)
    # Cap on concurrently running long/catalog-writer jobs (enrollment,
    # benchmark); beyond this a new writer job is refused with 409 JOB_BUSY.
    max_writer_jobs: int = Field(4, ge=1, le=32)
    # Parallel worker threads used inside a single batch/enrollment/benchmark job.
    intra_job_workers: int = Field(4, ge=1, le=32)
    # How long a catalog mutation that accepted benchmark risk waits for the
    # benchmark to reach a pause checkpoint before giving up with 409.
    catalog_maintenance_timeout_seconds: float = Field(30.0, gt=0)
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
    fusion: ScoreFusionConfig = Field(default_factory=lambda: ScoreFusionConfig())
    emotion: EmotionConfig = Field(default_factory=lambda: EmotionConfig())
    stt: STTConfig = Field(default_factory=lambda: STTConfig())
    tts: TTSConfig = Field(default_factory=lambda: TTSConfig())
    search: SearchConfig = Field(default_factory=lambda: SearchConfig())
    identification: IdentificationConfig = Field(default_factory=lambda: IdentificationConfig())
    verification: VerificationConfig = Field(default_factory=lambda: VerificationConfig())
    enrollment: EnrollmentConfig = Field(default_factory=lambda: EnrollmentConfig())
    speaker_management: SpeakerManagementConfig = Field(
        default_factory=lambda: SpeakerManagementConfig()
    )
    channel_role: ChannelRoleConfig = Field(default_factory=lambda: ChannelRoleConfig())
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
        if (
            self.vad.enabled
            and self.vad.provider in {"firered", "ten"}
            and self.audio.target_sample_rate != 16_000
        ):
            raise ValueError(
                "audio.target_sample_rate must be 16000 when vad.provider is firered or ten"
            )
        return self


def overlay_config(config: ApplicationConfig, **sections: dict[str, Any]) -> ApplicationConfig:
    """Derive ``config`` with per-section field overlays, immutably.

    The trees are frozen, so a variant — a benchmark profile, a test fixture, a
    smoke-run configuration — is built as an overlay instead of assignments
    into a tree someone else may hold. One level deep: nested rewrites (metric
    profile dictionaries) stay explicit at their call sites.

        overlay_config(base, search={"backend": "numpy"}, api={"auth_required": True})
    """
    return config.model_copy(
        update={
            name: getattr(config, name).model_copy(update=update)
            for name, update in sections.items()
        }
    )
