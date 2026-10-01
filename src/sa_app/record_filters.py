"""Per-source record-filter quick set for enrollment runs.

The enrollment screen offers a "quick set" of record-filter options where the
operator picks the source: minimum duration, minimum file size, maximum
duration, the over-duration policy and a head/tail crop window. The set is
saved on the source's registry record and applied to enrollment runs started
for that source by handing a filtered audio configuration to
:meth:`EnrollmentService.with_audio_config`; the live service graph is never
mutated. Knobs left empty keep following the global ``audio`` configuration,
and the standard enrollment folds (the hard-filter floor and tail window in
:meth:`EnrollmentConfig.effective_audio_config`) still apply on top, so global
hard filtering keeps its documented precedence over the quick set.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from sa_core.config.models import AudioConfig

if TYPE_CHECKING:
    from sa_app.config.assembly import ApplicationConfig

logger = logging.getLogger("sa_app.record_filters")

#: Maps each quick-set knob to the :class:`AudioConfig` field it overrides.
_FILTER_TO_AUDIO_FIELD = {
    "minDurationSeconds": "min_file_duration_seconds",
    "minSizeBytes": "min_file_size_bytes",
    "maxDurationSeconds": "max_duration_seconds",
    "overDurationPolicy": "over_duration_policy",
    "cropOrigin": "analysis_window_origin",
    "cropSeconds": "analysis_window_seconds",
}


class RecordFilters(BaseModel):
    """The record-filter knobs the enrollment screen offers per data source.

    Every knob is optional: ``None`` follows the global ``audio``
    configuration and an explicit value overrides it for the enrollment runs of
    the source that saved it. Field names are camelCase to match the registry's
    record vocabulary (``speakerIdPattern``, ``folderLayout``).
    """

    model_config = ConfigDict(extra="forbid")

    minDurationSeconds: float | None = Field(None, ge=0)
    minSizeBytes: int | None = Field(None, ge=0)
    maxDurationSeconds: float | None = Field(None, gt=0)
    overDurationPolicy: Literal["reject", "truncate"] | None = None
    cropOrigin: Literal["full", "head", "tail"] | None = None
    cropSeconds: float | None = Field(None, ge=0)

    @classmethod
    def from_audio_config(cls, audio: AudioConfig) -> RecordFilters:
        """Seed the quick-set form with the values ``audio`` already carries."""
        return cls(
            minDurationSeconds=audio.min_file_duration_seconds,
            minSizeBytes=audio.min_file_size_bytes,
            maxDurationSeconds=audio.max_duration_seconds,
            overDurationPolicy=audio.over_duration_policy,
            cropOrigin=audio.analysis_window_origin,
            cropSeconds=audio.analysis_window_seconds,
        )

    def apply_to(self, audio: AudioConfig) -> AudioConfig:
        """Overlay the set knobs onto ``audio`` and return the validated copy."""
        changes = {
            _FILTER_TO_AUDIO_FIELD[key]: value
            for key, value in self.model_dump(exclude_none=True).items()
        }
        if not changes:
            return audio
        return AudioConfig.model_validate({**audio.model_dump(), **changes})


def filters_from_record(source: dict[str, Any] | None) -> RecordFilters | None:
    """Return the quick set saved on a registry record, when it has a valid one.

    A record without ``recordFilters`` — every legacy record — means the global
    audio configuration governs the run and yields ``None``. A corrupted blob
    is logged and ignored rather than taking enrollment down for the source.
    """
    if not source:
        return None
    raw = source.get("recordFilters")
    if not raw:
        return None
    try:
        return RecordFilters.model_validate(raw)
    except ValidationError as exc:
        logger.warning("Ignoring invalid recordFilters on source %s: %s", source.get("id"), exc)
        return None


def run_enrollment_overrides(
    config: ApplicationConfig, source: dict[str, Any] | None
) -> tuple[ApplicationConfig, AudioConfig] | None:
    """Build the run-scoped enrollment overrides for a source's quick set.

    Returns ``(settings, base_audio)`` — a copy of ``config`` whose ``audio``
    carries the saved filters (so the extraction fingerprint stays truthful)
    and the filtered base audio to hand to
    :meth:`EnrollmentService.with_audio_config` — or ``None`` when the source
    has no saved quick set.
    """
    filters = filters_from_record(source)
    if filters is None:
        return None
    base_audio = filters.apply_to(config.audio)
    return config.model_copy(update={"audio": base_audio}), base_audio
