"""Typed launch configurations for stored job run configurations.

Both presentation surfaces persist the parameters a background job was
launched with, so a finished run can be re-run as-is or taken back into its
form for editing: UI form launches store their normalized form values, JSON
API launches store the raw request values marked ``via: "api"``. The stored
JSON is read back through these models — the database payload is untrusted
input at the boundary, so it is validated here before anything reaches a
workflow again. The REST endpoint ``POST /v1/jobs/{id}/rerun`` relaunches
API launches only; the operator UI re-runs its own launches and, where a
stored API launch can replay or map back onto a form, offers the same
actions on its job cards (see :func:`ui_card_actions` and
:func:`ui_form_config`).
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal, cast

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from sa_app.api.analysis import ANALYSIS_OPERATIONS, validate_json_batch
from sa_app.application.benchmark_sampling import validate_scope

#: The job kinds whose UI form launches are stored and re-runnable from the
#: operator UI. The API's ``analysis`` kind is deliberately absent (the UI's
#: equivalent is ``analyze``), and API-marked configs are rejected below, so
#: each surface only relaunches what it launched.
RERUNNABLE_KINDS = frozenset({"analyze", "enroll", "benchmark"})

#: The JSON API job kinds whose request launches are stored and re-runnable
#: through ``POST /v1/jobs/{jobId}/rerun``. One-shot inference jobs share the
#: ``analysis`` kind but store no configuration, so they stop at the mapping
#: check inside :func:`parse_api_job_config`.
API_RERUNNABLE_KINDS = frozenset({"analysis", "enroll", "benchmark"})

#: Malformed endpoint values can only come from a tampered store row, so
#: dispatch failure is a conflict (409), not a run.
_UNKNOWN_ENDPOINT = "Job configuration endpoint {endpoint!r} has no re-run path"


def _validate_scope_option(options: dict[str, Any]) -> None:
    """Re-check a stored benchmark option mapping against the scope contract."""
    scope = options.get("scope")
    if isinstance(scope, dict):
        validate_scope(scope)


class _JobConfig(BaseModel):
    """Shared plumbing: camelCase storage keys over snake_case fields."""

    model_config = ConfigDict(populate_by_name=True)

    def stored(self) -> dict[str, Any]:
        """The JSON-safe form persisted in the job snapshot."""
        return self.model_dump(by_alias=True, exclude_none=True)


class AnalyzeJobConfig(_JobConfig):
    source_id: str = Field(alias="sourceId", min_length=1)
    relative_path: str = Field(alias="relativePath", min_length=1)
    operation: str = "identify"
    metric: str | None = None
    speaker_id: str | None = Field(default=None, alias="speakerId")

    @field_validator("operation")
    @classmethod
    def _known_operation(cls, value: str) -> str:
        if value not in ANALYSIS_OPERATIONS:
            raise ValueError(f"Unsupported analysis operation: {value}")
        return value

    def payload(self) -> dict[str, Any]:
        """The workflow payload ``analyze_data_source_file`` reads."""
        return {
            "operation": self.operation,
            "metric": self.metric,
            "speakerId": self.speaker_id,
        }


class EnrollJobConfig(_JobConfig):
    source_id: str = Field(alias="sourceId", min_length=1)
    selection: Literal["all", "count", "selected"] = "all"
    speaker_ids: list[str] = Field(default_factory=list, alias="speakerIds")
    limit: int = Field(default=0, ge=0)
    fixed_channel_index: int | None = Field(default=None, alias="fixedChannelIndex", ge=0)
    gsm_mode: Literal["roles", "split"] = Field(default="roles", alias="gsmMode")

    @model_validator(mode="after")
    def _selected_needs_speakers(self) -> EnrollJobConfig:
        if self.selection == "selected" and not self.speaker_ids:
            raise ValueError("selection 'selected' requires at least one speakerId")
        return self

    def payload(self) -> dict[str, Any]:
        """The workflow payload ``enroll_data_source`` reads."""
        return {
            "selection": self.selection,
            "speakerIds": list(self.speaker_ids),
            "limit": self.limit,
            "fixedChannelIndex": self.fixed_channel_index,
            "gsmMode": self.gsm_mode,
        }


class BenchmarkJobConfig(_JobConfig):
    dataset_path: str = Field(alias="datasetPath", min_length=1)
    options: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _known_options(self) -> BenchmarkJobConfig:
        _validate_scope_option(self.options)
        return self


class _ApiJobConfig(_JobConfig):
    """Shared plumbing for JSON-API launches: origin marker and replay contract.

    The endpoint fields double as the dispatch key in
    :func:`parse_api_job_config`; ``via`` marks the config as API-launched so
    :func:`parse_job_config` refuses it on the UI side.
    """

    via: Literal["api"] = "api"

    #: The job kind the matching endpoint begins; dispatch cross-checks it
    #: against the stored record so a tampered row cannot swap kinds.
    job_kind: ClassVar[str]
    #: Upload launches consumed their files with the request, so they are
    #: recorded for the job history but refuse to replay (422).
    replayable: ClassVar[bool] = True


class ApiAnalysisBatchConfig(_ApiJobConfig):
    """A JSON batch body, stored as sent and re-validated on every read."""

    job_kind: ClassVar[str] = "analysis"
    endpoint: Literal["analysis-batch"] = "analysis-batch"
    payload: dict[str, Any]

    @model_validator(mode="after")
    def _payload_validates(self) -> ApiAnalysisBatchConfig:
        try:
            validate_json_batch(self.payload)
        except HTTPException as exc:
            raise ValueError(str(exc.detail)) from exc
        return self


class ApiProcessFileConfig(AnalyzeJobConfig, _ApiJobConfig):
    """One source-relative file operation, as launched by the process endpoint."""

    job_kind: ClassVar[str] = "analysis"
    endpoint: Literal["data-source-process"] = "data-source-process"


class ApiAnalysisUploadConfig(_ApiJobConfig):
    """A multipart analysis batch: recorded for provenance only.

    The uploaded files were consumed with their request, so a finished job of
    this shape answers 422 instead of pretending to be replayable.
    """

    job_kind: ClassVar[str] = "analysis"
    replayable: ClassVar[bool] = False
    endpoint: Literal["analysis-batch-upload"] = "analysis-batch-upload"
    operation: str = "identify"
    metric: str | None = None
    speaker_id: str | None = Field(default=None, alias="speakerId")
    all_metrics: bool = Field(default=False, alias="allMetrics")
    relative_paths: list[str] = Field(alias="relativePaths")


class ApiGsmEnrollConfig(_ApiJobConfig):
    """A GSM-folder enrollment, captured leniently.

    The directory allowlist and the phone selection are checked again at the
    re-run boundary and by the run itself, so the stored values only need to
    be shape-valid here.
    """

    job_kind: ClassVar[str] = "enroll"
    endpoint: Literal["gsm-enroll"] = "gsm-enroll"
    directory: str = ""
    split: bool = False
    phone_numbers: list[str] = Field(default_factory=list, alias="phoneNumbers")

    def payload(self) -> dict[str, Any]:
        """The workflow payload ``sa_app.api.workflows.run_gsm_enroll`` reads."""
        return {
            "directory": self.directory,
            "split": self.split,
            "phoneNumbers": list(self.phone_numbers),
        }


class ApiDataSourceEnrollConfig(_ApiJobConfig):
    """A source-enrollment body, stored verbatim for the shared workflow."""

    job_kind: ClassVar[str] = "enroll"
    endpoint: Literal["data-source-enroll"] = "data-source-enroll"
    source_id: str = Field(alias="sourceId", min_length=1)
    payload: dict[str, Any]


class ApiEnrollmentBatchConfig(_ApiJobConfig):
    """A multipart enrollment batch: recorded for provenance only."""

    job_kind: ClassVar[str] = "enroll"
    replayable: ClassVar[bool] = False
    endpoint: Literal["enrollment-batch-upload"] = "enrollment-batch-upload"
    source_type: str = Field(alias="sourceType")
    relative_paths: list[str] = Field(alias="relativePaths")
    fixed_channel_index: int | None = Field(default=None, alias="fixedChannelIndex")
    manifest_name: str | None = Field(default=None, alias="manifestFileName")
    mapping_name: str | None = Field(default=None, alias="mappingFileName")


class ApiEnrollmentRecordingConfig(_ApiJobConfig):
    """A single recording upload: recorded for provenance only."""

    job_kind: ClassVar[str] = "enroll"
    replayable: ClassVar[bool] = False
    endpoint: Literal["enrollment-recording-upload"] = "enrollment-recording-upload"
    recording_id: str | None = Field(default=None, alias="recordingId")
    display_name: str | None = Field(default=None, alias="displayName")
    file_name: str | None = Field(default=None, alias="fileName")


class ApiBenchmarkConfig(_ApiJobConfig):
    """A dashboard benchmark's dataset and option overrides."""

    job_kind: ClassVar[str] = "benchmark"
    endpoint: Literal["benchmark-run"] = "benchmark-run"
    dataset_path: str = Field(alias="datasetPath", min_length=1)
    configuration: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _known_options(self) -> ApiBenchmarkConfig:
        _validate_scope_option(self.configuration)
        return self


#: Every stored JSON-API launch configuration, dispatched by its endpoint key.
ApiJobConfig = (
    ApiAnalysisBatchConfig
    | ApiProcessFileConfig
    | ApiAnalysisUploadConfig
    | ApiGsmEnrollConfig
    | ApiDataSourceEnrollConfig
    | ApiEnrollmentBatchConfig
    | ApiEnrollmentRecordingConfig
    | ApiBenchmarkConfig
)

_API_ENDPOINT_MODELS: dict[str, type[_ApiJobConfig]] = {
    "analysis-batch": ApiAnalysisBatchConfig,
    "data-source-process": ApiProcessFileConfig,
    "analysis-batch-upload": ApiAnalysisUploadConfig,
    "gsm-enroll": ApiGsmEnrollConfig,
    "data-source-enroll": ApiDataSourceEnrollConfig,
    "enrollment-batch-upload": ApiEnrollmentBatchConfig,
    "enrollment-recording-upload": ApiEnrollmentRecordingConfig,
    "benchmark-run": ApiBenchmarkConfig,
}


def parse_job_config(
    kind: str, data: Any
) -> AnalyzeJobConfig | EnrollJobConfig | BenchmarkJobConfig:
    """Validate a stored UI run configuration for relaunch.

    Raises ``ValueError`` for a kind without a re-runnable configuration, a
    payload that is not a mapping, or a payload the JSON API launched (which
    re-runs through ``POST /v1/jobs/{jobId}/rerun`` instead); malformed field
    values raise pydantic's ``ValidationError``. Both are boundary rejections,
    not run failures.
    """

    if kind not in RERUNNABLE_KINDS:
        raise ValueError(f"Job kind '{kind}' has no re-runnable configuration")
    if not isinstance(data, dict):
        raise ValueError("Job configuration must be a mapping")
    if data.get("via") == "api":
        raise ValueError(
            "This job was launched through the JSON API; re-run it with POST /v1/jobs/{jobId}/rerun"
        )
    if kind == "analyze":
        return AnalyzeJobConfig.model_validate(data)
    if kind == "enroll":
        return EnrollJobConfig.model_validate(data)
    return BenchmarkJobConfig.model_validate(data)


def parse_api_job_config(kind: str, data: Any) -> ApiJobConfig:
    """Validate a stored JSON-API run configuration for relaunch.

    Mirrors :func:`parse_job_config` in reverse: kinds outside
    :data:`API_RERUNNABLE_KINDS`, UI-launched payloads, unknown or
    kind-mismatched endpoints and a configuration-less (one-shot) job all
    raise ``ValueError`` (409 at the endpoint); malformed field values raise
    pydantic's ``ValidationError`` (422).
    """

    if kind not in API_RERUNNABLE_KINDS:
        raise ValueError(f"Job kind '{kind}' has no re-runnable configuration")
    if data is None:
        raise ValueError("This job has no re-runnable configuration")
    if not isinstance(data, dict):
        raise ValueError("Job configuration must be a mapping")
    if data.get("via") != "api":
        raise ValueError(
            "This job was launched through the operator UI; re-run it from the job list"
        )
    endpoint = data.get("endpoint")
    model = _API_ENDPOINT_MODELS.get(str(endpoint))
    if model is None:
        raise ValueError(_UNKNOWN_ENDPOINT.format(endpoint=endpoint))
    if model.job_kind != kind:
        raise ValueError(f"Job kind '{kind}' does not match its stored configuration")
    return cast(ApiJobConfig, model.model_validate(data))


def ui_form_config(
    kind: str, data: Any
) -> AnalyzeJobConfig | EnrollJobConfig | BenchmarkJobConfig | None:
    """The UI form values a stored JSON-API launch can be taken back into.

    The operator UI offers Edit only where a form exists to edit: source
    enrollment and benchmarks store their request values in the shape the
    forms use, so those map back and prefill; the phone-folder GSM launch,
    the analysis batch's raw payload and the upload launches have no form
    equivalent and return ``None`` (the form renders fresh).
    """

    config = parse_api_job_config(kind, data)
    if isinstance(config, ApiDataSourceEnrollConfig):
        try:
            return EnrollJobConfig.model_validate(
                {
                    "sourceId": config.source_id,
                    "selection": config.payload.get("selection", "all"),
                    "speakerIds": config.payload.get("speakerIds", []),
                    "limit": config.payload.get("limit", 0),
                    "fixedChannelIndex": config.payload.get("fixedChannelIndex"),
                    "gsmMode": config.payload.get("gsmMode", "roles"),
                }
            )
        except ValidationError:
            return None
    if isinstance(config, ApiBenchmarkConfig):
        try:
            return BenchmarkJobConfig.model_validate(
                {"datasetPath": config.dataset_path, "options": config.configuration}
            )
        except ValidationError:
            return None
    return None


def ui_card_actions(kind: str, data: Any) -> tuple[bool, bool]:
    """Whether a stored job card may offer Re-run and Edit on the operator UI.

    A UI launch offers both, as always. A JSON API launch offers Re-run
    wherever it can replay — upload launches consumed their files with their
    request — and Edit only where :func:`ui_form_config` maps it back onto a
    form; a configuration that does not parse offers neither, so a card
    never presents an action that could only answer with a refusal.
    """

    if isinstance(data, dict) and data.get("via") == "api":
        try:
            config = parse_api_job_config(kind, data)
        except (ValueError, ValidationError):
            return False, False
        if not config.replayable:
            return False, False
        return True, ui_form_config(kind, data) is not None
    try:
        parse_job_config(kind, data)
    except (ValueError, ValidationError):
        return False, False
    return True, True
