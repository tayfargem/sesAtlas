"""Persisting what an enrollment run did, for the per-speaker detail page.

The catalog stores what a speaker *is* — its profiles, its references, the
extraction settings on each reference. It stores nothing about *how the run that
built it went*: which settings were in force, which recordings were rejected and
why. Those facts live only in the job snapshot, and the job store is a rolling
window, so "why is this profile thin" has no answer a week later.

This recorder writes them down as the run proceeds. It owns no policy: the
settings it stores are handed in already resolved, because the configuration in
force for a source is the record filters folded through the effective audio
config, not the configuration file.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import uuid4

if TYPE_CHECKING:
    from .service import EnrollmentService


class EnrollmentRunRecorder:
    """Write an enrollment run's settings, per-speaker outcomes and skips.

    The repository owns the tables; this class exists so the enrollment service
    and the batch loop do not each grow their own half of the write sequence, and
    so a caller that does not want a run recorded can pass nothing at all.
    """

    def __init__(self, repository: Any):
        self.repository = repository

    def begin(
        self,
        service: EnrollmentService,
        *,
        source_kind: str,
        settings: dict[str, Any],
        data_source_id: str | None = None,
        data_source_name: str | None = None,
    ) -> str:
        """Open a run row and return its id.

        ``settings`` must be the configuration the run actually applies. A
        recorder that read the service back would store the live config, which
        for a filtered source is not what the run used.
        """
        run_id = uuid4().hex
        self.repository.start_enrollment_run(
            run_id,
            source_kind=source_kind,
            settings=settings,
            model_key=service.embedder.model_key,
            data_source_id=data_source_id,
            data_source_name=data_source_name,
        )
        return run_id

    def record_speaker(
        self,
        run_id: str,
        speaker_id: str,
        *,
        status: str,
        is_new: bool,
        file_count: int,
        speech_duration_seconds: float | None,
        display_name: str | None,
    ) -> None:
        self.repository.record_enrollment_speaker(
            run_id,
            speaker_id,
            status=status,
            is_new=is_new,
            file_count=file_count,
            speech_duration_seconds=speech_duration_seconds,
            display_name=display_name,
        )

    def record_warnings(self, run_id: str, speaker_id: str, warnings: list[str]) -> None:
        """Keep a speaker's per-file skip reasons.

        ``EnrollmentService.enroll`` writes each one as ``"<file>: <reason>"``,
        so the split is on the first colon. A warning that does not carry a file
        name (a whole-run message) is recorded against the speaker id, which is
        what it is about.
        """
        rows: list[tuple[str, str]] = []
        for warning in warnings:
            name, separator, reason = warning.partition(": ")
            rows.append((name, reason) if separator else (speaker_id, warning))
        self.repository.record_run_warnings(run_id, speaker_id, rows)

    def finish(
        self, run_id: str, *, total_speakers: int, enrolled_count: int, failed_count: int
    ) -> None:
        self.repository.finish_enrollment_run(
            run_id,
            total_speakers=total_speakers,
            enrolled_count=enrolled_count,
            failed_count=failed_count,
        )
