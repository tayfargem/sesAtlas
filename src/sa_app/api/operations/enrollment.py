"""Enrollment operations for the inference executor."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any
import tempfile

import numpy as np
import soundfile as sf

from sa_app.api.serializers import serialize
from sa_core.exceptions import (
    EnrollmentValidationError,
    ModelUnavailableError,
    SpeakerRecognitionError,
)
from dataclasses import replace
from sa_core.utils.speaker_ids import generate_unique_speaker_id
from sa_speaker.enrollment import (
    analyze_gsm_folder,
    analyze_named_gsm_folder,
    write_gsm_csv_report,
)
from sa_speaker.enrollment.gsm import serialize_gsm_report


def op_enroll(runtime: Any, *, path: Any = None, paths: list | tuple | None = None, speaker_id: str | None = None, display_name: str | None = None, mode: str | None = None, **kwargs: Any) -> dict[str, Any]:
    enroll_paths = [Path(item) for item in (paths or [])]
    generated = False
    effective_display: str | None
    if mode == "newPerson":
        label = (display_name or speaker_id or "").strip()
        if not label:
            raise ValueError("A display name or speaker id is required in newPerson mode")
        external_id = generate_unique_speaker_id(label, runtime.repository.has_speaker)
        effective_display = label
        generated = True
    else:
        external_id = speaker_id or ""
        effective_display = display_name
    enroll_result = runtime.enrollment.enroll(external_id, enroll_paths, effective_display)
    result_payload = (
        serialize({**asdict(enroll_result), "generatedId": True})
        if generated
        else serialize(enroll_result)
    )
    return result_payload


def op_gsm_analyze(runtime: Any, *, directory: str | None = None, csv_output: str | None = None, **kwargs: Any) -> dict[str, Any]:
    if directory is None:
        raise ValueError("directory is required")
    enrollment_config = runtime.config.enrollment
    if enrollment_config.gsm_use_channel_sides:
        report = analyze_gsm_folder(
            directory,
            preprocessor=runtime.enrollment.preprocessor,
            vad=runtime.enrollment.vad,
            max_correlation=enrollment_config.gsm_max_correlation,
            min_energy=enrollment_config.gsm_min_channel_energy,
        )
    else:
        report = analyze_named_gsm_folder(directory)
    if csv_output:
        csv_path = write_gsm_csv_report(report, csv_output)
    else:
        from datetime import UTC, datetime
        from uuid import uuid4
        from pathlib import Path as P

        default_csv = P(runtime.config.paths.reports) / (
            f"gsm-analysis-{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid4().hex[:6]}.csv"
        )
        default_csv.parent.mkdir(parents=True, exist_ok=True)
        csv_path = write_gsm_csv_report(report, default_csv)
    return serialize({"csv_output": str(csv_path), **serialize_gsm_report(report)})


def op_enroll_detected(
    runtime: Any,
    *,
    path: Any = None,
    speaker_label: str | None = None,
    display_name: str | None = None,
    mode: str | None = None,
    speaker_id: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    if path is None:
        raise ValueError("An audio path is required")
    label = speaker_label or ""
    try:
        extracted = runtime.pipeline.detected_speaker_clips(path, label)
    except KeyError as exc:
        raise EnrollmentValidationError(
            f"No speaker labelled '{label}' was found in the analysis. "
            "Re-run the analysis if the result is stale."
        ) from exc
    clips = extracted["clips"]
    if not clips:
        raise EnrollmentValidationError("The selected speaker has no audio segments")
    sample_rate = extracted["sample_rate"]
    disp = (display_name or "").strip() or None
    generated = False
    sid = ""
    with tempfile.TemporaryDirectory(prefix="sesatlas-enroll-") as temporary:
        clip_paths = [Path(temporary) / "speaker.wav"]
        sf.write(
            clip_paths[0],
            np.concatenate([np.asarray(samples, dtype=np.float32) for samples in clips]),
            sample_rate,
        )
        if mode == "existing":
            sid = speaker_id or ""
            if not sid:
                raise ValueError("speakerId is required in existing mode")
            enroll_result = runtime.enrollment.enroll(
                sid, clip_paths, disp, apply_hard_filter=False
            )
        else:
            gen_label = disp or label
            sid = generate_unique_speaker_id(gen_label, runtime.repository.has_speaker)
            enroll_result = runtime.enrollment.enroll(
                sid, clip_paths, gen_label, apply_hard_filter=False
            )
            generated = True
    response = serialize(asdict(enroll_result))
    response["generatedId"] = generated
    response["clipCount"] = len(clips)
    return response


OPERATIONS = {
    "enroll": op_enroll,
    "gsm_analyze": op_gsm_analyze,
    "enroll_detected": op_enroll_detected,
}