"""Typed launch configurations for the operator UI's background jobs.

The three UI job kinds (analyze, enroll, benchmark) store their launch
parameters in the durable job snapshot, so a finished run can be re-run as-is
or taken back into its form for editing. The stored JSON is read back through
these models: the database payload is untrusted input at the boundary, so it
is validated here before anything reaches a workflow again.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from sa_app.api.analysis import ANALYSIS_OPERATIONS
from sa_app.application.benchmark_sampling import validate_scope

#: The job kinds whose launch parameters are stored and re-runnable. The JSON
#: API's own kinds are deliberately absent: their request payloads are not
#: persisted, so there is nothing honest to re-run from.
RERUNNABLE_KINDS = frozenset({"analyze", "enroll", "benchmark"})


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
        scope = self.options.get("scope")
        if isinstance(scope, dict):
            validate_scope(scope)
        return self


def parse_job_config(
    kind: str, data: Any
) -> AnalyzeJobConfig | EnrollJobConfig | BenchmarkJobConfig:
    """Validate a stored run configuration for relaunch.

    Raises ``ValueError`` for a kind without a re-runnable configuration or a
    payload that is not a mapping; malformed field values raise pydantic's
    ``ValidationError``. Both are boundary rejections, not run failures.
    """

    if kind not in RERUNNABLE_KINDS:
        raise ValueError(f"Job kind '{kind}' has no re-runnable configuration")
    if not isinstance(data, dict):
        raise ValueError("Job configuration must be a mapping")
    if kind == "analyze":
        return AnalyzeJobConfig.model_validate(data)
    if kind == "enroll":
        return EnrollJobConfig.model_validate(data)
    return BenchmarkJobConfig.model_validate(data)
