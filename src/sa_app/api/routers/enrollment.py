"""Enrollment routes: uploads, batches, recordings, GSM folders and saves.

Reads runtime state from ``app.state`` rather than closing over the
composition root, matching the other routers under ``sa_app/api/routers/``.
"""

from __future__ import annotations

import tempfile
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal

import numpy as np
import soundfile as sf
from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from sa_app.api.helpers import (
    batch_upload_destination,
    ensure_allowed_data_path,
    temp_upload_file,
)
from sa_app.api.jobs import JobHandle, JobManager
from sa_app.api.runtime import current_services
from sa_app.api.serializers import serialize
from sa_app.api.workflows import enroll_data_source
from sa_app.application.source_resolution import (
    SourceExpiredError,
    SourceNotFoundError,
    SourcePathError,
)
from sa_app.application.source_resolution import (
    resolve_process_source as resolve_process_source_value,
)
from sa_core.exceptions import (
    EnrollmentValidationError,
    NoSpeechDetectedError,
    SpeakerRecognitionError,
)
from sa_core.utils.speaker_ids import generate_unique_speaker_id
from sa_speaker.enrollment import (
    BatchEnrollmentEntry,
    EnrollmentService,
    analyze_gsm_folder,
    analyze_named_gsm_folder,
    enroll_batch,
    entries_from_directory,
    entries_from_external_mapping,
    entries_from_gsm_directory,
    entries_from_manifest,
    filter_entries_by_phones,
    register_gsm_recordings_split,
    serialize_gsm_report,
    write_gsm_csv_report,
)
from sa_speaker.types import BatchEnrollmentResult, RecordingEnrollmentResult

router = APIRouter()

if TYPE_CHECKING:
    from sa_app.api.app import ServiceState


def _checkpoint_advance(handle: JobHandle, done: int, total: int, current: str) -> None:
    handle.checkpoint()
    handle.advance(current=current)


def _checkpoint_update(handle: JobHandle, done: int, total: int, current: str) -> None:
    handle.checkpoint()
    handle.update(done=done, total=total, current=current)


def _run_enroll_batch(
    handle: JobHandle,
    service: EnrollmentService,
    entries: list[BatchEnrollmentEntry],
    source: str,
) -> BatchEnrollmentResult:
    handle.claim_ownership()
    return enroll_batch(service, entries, source, progress_cb=partial(_checkpoint_advance, handle))


def _run_enroll_recording(
    handle: JobHandle,
    service: EnrollmentService,
    recording_id: str,
    path: Path,
    display_name: str | None,
) -> RecordingEnrollmentResult:
    handle.claim_ownership()
    return service.enroll_recording(
        recording_id,
        path,
        display_name=display_name,
        progress_cb=partial(_checkpoint_update, handle),
    )


def _resolve_process_source(request: Request, source: dict[str, Any]) -> Path:
    state = request.app.state.service_state
    try:
        return resolve_process_source_value(
            source,
            playback=request.app.state.playback,
            data_sources=request.app.state.data_sources,
            enrollment_root=state.config.paths.enrollment,
            allowed_data_roots=state.config.api.allowed_data_roots,
        )
    except SourceExpiredError as exc:
        raise HTTPException(status_code=410, detail=str(exc)) from exc
    except SourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SourcePathError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


async def save_upload(upload: UploadFile, max_bytes: int) -> Path:
    payload = await upload.read(max_bytes + 1)
    if len(payload) > max_bytes:
        raise HTTPException(status_code=413, detail="Uploaded audio exceeds max_upload_bytes")
    suffix = Path(upload.filename or "audio.wav").suffix or ".wav"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
        handle.write(payload)
    return Path(handle.name)


async def save_batch_upload(
    upload: UploadFile, root: Path, relative_path: str, max_bytes: int
) -> Path:
    destination = batch_upload_destination(root, relative_path)
    payload = await upload.read(max_bytes + 1)
    if len(payload) > max_bytes:
        raise HTTPException(status_code=413, detail="Uploaded audio exceeds max_upload_bytes")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(payload)
    return destination


@router.post("/v1/enrollment")
async def enroll(
    request: Request,
    speaker_id: Annotated[str, Form()],
    audio_files: Annotated[list[UploadFile], File()],
    display_name: Annotated[str | None, Form()] = None,
    mode: Annotated[Literal["existing", "newPerson"], Form()] = "existing",
):
    state = request.app.state.service_state
    paths: list[Path] = []
    try:
        # Saved inside the try: an oversized or aborted Nth upload must not
        # leak the temp files already written for uploads 1..N-1.
        for upload in audio_files:
            paths.append(await save_upload(upload, state.config.api.max_upload_bytes))
        effective_display = display_name
        if mode == "newPerson":
            label = (display_name or speaker_id).strip()
            if not label:
                raise HTTPException(
                    status_code=422,
                    detail="A display name or speaker id is required in newPerson mode",
                )

            def _enroll_new_person():
                # Services resolve inside the worker thread: the first
                # resolution loads the models and must not block the event
                # loop (every other request would wait behind it).
                repository = current_services(state).repository
                external_id = generate_unique_speaker_id(label, repository.has_speaker)
                return current_services(state).enrollment.enroll(external_id, paths, label)

            result = await run_in_threadpool(_enroll_new_person)
            return serialize({**asdict(result), "generatedId": True})
        result = await run_in_threadpool(
            lambda: current_services(state).enrollment.enroll(speaker_id, paths, effective_display)
        )
        return serialize(result)
    finally:
        for path in paths:
            path.unlink(missing_ok=True)


@router.post("/v1/enrollment/batch")
async def enroll_batch_endpoint(
    request: Request,
    source_type: Annotated[Literal["directory", "manifest", "external_mapping"], Form()],
    audio_files: Annotated[list[UploadFile], File()],
    relative_paths: Annotated[list[str], Form()],
    manifest_file: Annotated[UploadFile | None, File()] = None,
    mapping_file: Annotated[UploadFile | None, File()] = None,
    fixed_channel_index: Annotated[int | None, Form()] = None,
):
    state = request.app.state.service_state
    job_manager: JobManager = request.app.state.job_manager
    if len(audio_files) != len(relative_paths):
        raise EnrollmentValidationError(
            "audio_files and relative_paths must contain the same number of items"
        )
    handle = job_manager.begin(
        "enroll",
        len(audio_files),
        "Yüklemeler hazırlanıyor…",
        phase="upload",
        controllable=True,
        job_class="writer",
    )
    try:
        return await _run_batch_enrollment(
            state,
            source_type,
            audio_files,
            relative_paths,
            manifest_file,
            mapping_file,
            fixed_channel_index,
            handle,
        )
    except Exception as exc:
        handle.fail(str(exc))
        raise
    finally:
        job_manager.finish(handle.job_id)


async def _run_batch_enrollment(
    state: ServiceState,
    source_type: str,
    audio_files: list[UploadFile],
    relative_paths: list[str],
    manifest_file: UploadFile | None,
    mapping_file: UploadFile | None,
    fixed_channel_index: int | None,
    handle: Any,
):
    with tempfile.TemporaryDirectory(prefix="speaker-batch-upload-") as temporary:
        root = Path(temporary)
        seen_paths: set[Path] = set()
        for index, (upload, relative_path) in enumerate(
            zip(audio_files, relative_paths, strict=True), start=1
        ):
            handle.update(done=index - 1, current=relative_path, phase="upload")
            destination = batch_upload_destination(root, relative_path)
            if destination in seen_paths:
                raise EnrollmentValidationError(
                    f"Duplicate batch upload relative path: {relative_path}"
                )
            seen_paths.add(destination)
            await save_batch_upload(upload, root, relative_path, state.config.api.max_upload_bytes)
        handle.update(done=len(audio_files), phase="upload")

        if source_type == "directory":
            entries = entries_from_directory(root, fixed_channel_index)
            source = "directory-upload"
        else:
            if manifest_file is None:
                raise EnrollmentValidationError(
                    "manifest_file is required when source_type is manifest"
                )
            manifest_path = root / "batch-enrollment.csv"
            manifest_payload = await manifest_file.read(state.config.api.max_upload_bytes + 1)
            if len(manifest_payload) > state.config.api.max_upload_bytes:
                raise HTTPException(
                    status_code=413,
                    detail="Uploaded manifest exceeds max_upload_bytes",
                )
            manifest_path.write_bytes(manifest_payload)
            if source_type == "external_mapping":
                if mapping_file is None:
                    raise EnrollmentValidationError(
                        "mapping_file is required for external_mapping source_type"
                    )
                mapping_path = root / "batch-identity-mapping.csv"
                mapping_payload = await mapping_file.read(state.config.api.max_upload_bytes + 1)
                if len(mapping_payload) > state.config.api.max_upload_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail="Uploaded mapping exceeds max_upload_bytes",
                    )
                mapping_path.write_bytes(mapping_payload)
                entries = entries_from_external_mapping(manifest_path, mapping_path)
            else:
                entries = entries_from_manifest(manifest_path, fixed_channel_index)
            resolved_root = root.resolve()
            if any(
                resolved_root not in audio_path.resolve().parents
                for entry in entries
                for audio_path in entry.files
            ):
                raise EnrollmentValidationError(
                    "Manifest audio paths must stay within the selected upload directory"
                )
            source = manifest_file.filename or "manifest-upload"

        handle.update(done=0, total=len(entries), current="Kayıt başlatılıyor…", phase="enroll")
        result = await run_in_threadpool(
            lambda: _run_enroll_batch(
                handle,
                current_services(state).enrollment,
                entries,
                source,
            )
        )
        return serialize(result)


@router.post("/v1/enrollment/recording")
async def enroll_recording_endpoint(
    request: Request,
    audio_file: Annotated[UploadFile, File()],
    recording_id: Annotated[str | None, Form()] = None,
    display_name: Annotated[str | None, Form()] = None,
):
    """Register every diarized speaker of one recording under recording-derived ids.

    Splitting is controlled by ``enrollment.register_recordings_split``;
    a multi-speaker recording registers ``544111_s1``, ``544111_s2`` ...,
    a single-speaker recording registers as ``544111``.
    """
    state = request.app.state.service_state
    job_manager: JobManager = request.app.state.job_manager
    handle = job_manager.begin(
        "enroll",
        1,
        "Kayıt işleniyor…",
        phase="enroll",
        controllable=True,
        job_class="writer",
    )
    try:
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            effective_id = (recording_id or "").strip() or Path(audio_file.filename or "").stem
            if not effective_id:
                raise HTTPException(status_code=422, detail="recording_id is required")
            result = await run_in_threadpool(
                lambda: _run_enroll_recording(
                    handle,
                    current_services(state).enrollment,
                    effective_id,
                    path,
                    display_name,
                )
            )
            return serialize(result)
    except (EnrollmentValidationError, SpeakerRecognitionError) as exc:
        handle.fail(str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        job_manager.finish(handle.job_id)


@router.post("/v1/enrollment/gsm-analyze")
def gsm_analyze_endpoint(request: Request, payload: Annotated[dict[str, Any], Body()]):
    """Categorize GSM recordings (channel sides or filename direction terms)."""
    state = request.app.state.service_state
    try:
        directory = ensure_allowed_data_path(
            str(payload.get("directory", "")), state.config.api.allowed_data_roots
        )
        enrollment_config = state.config.enrollment
        if enrollment_config.gsm_use_channel_sides:
            runtime = current_services(state)
            report = analyze_gsm_folder(
                directory,
                preprocessor=runtime.enrollment.preprocessor,
                vad=runtime.enrollment.vad,
                max_correlation=enrollment_config.gsm_max_correlation,
                min_energy=enrollment_config.gsm_min_channel_energy,
            )
        else:
            report = analyze_named_gsm_folder(directory)
        csv_output: Path | None = None
        raw_output = str(payload.get("csvOutput", "") or "").strip()
        if raw_output:
            csv_output = write_gsm_csv_report(
                report,
                ensure_allowed_data_path(raw_output, state.config.api.allowed_data_roots),
            )
        else:
            # Server-chosen default under paths.reports: not CWD-relative, and
            # unique per run so concurrent analyses never overwrite each other.
            default_csv = state.config.paths.reports / (
                f"gsm-analysis-{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}.csv"
            )
            default_csv.parent.mkdir(parents=True, exist_ok=True)
            csv_output = write_gsm_csv_report(report, default_csv)
        return serialize(
            {
                "csv_output": str(csv_output),
                **serialize_gsm_report(report),
            }
        )
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/v1/enrollment/gsm-enroll")
def gsm_enroll_endpoint(request: Request, payload: Annotated[dict[str, Any], Body()]):
    """Enroll customer/call-center or diarized speakers from a GSM folder."""
    state = request.app.state.service_state
    job_manager: JobManager = request.app.state.job_manager
    handle = job_manager.begin(
        "enroll", 0, "GSM klasörü taranıyor…", phase="enroll", controllable=True, job_class="writer"
    )
    try:
        directory = ensure_allowed_data_path(
            str(payload.get("directory", "")), state.config.api.allowed_data_roots
        )
        enrollment_config = state.config.enrollment
        runtime = current_services(state)
        split = bool(payload.get("split", False))
        selected_phones = {str(item) for item in payload.get("phoneNumbers", []) if str(item)}
        if split:
            reports = register_gsm_recordings_split(
                directory,
                runtime.enrollment,
                selected_phones=selected_phones or None,
                progress_cb=partial(_checkpoint_update, handle),
            )
            return serialize(reports)
        entries = entries_from_gsm_directory(
            directory,
            preprocessor=runtime.enrollment.preprocessor,
            vad=runtime.enrollment.vad,
            use_channel_sides=enrollment_config.gsm_use_channel_sides,
            extract_roles=enrollment_config.gsm_extract_roles,
            max_correlation=enrollment_config.gsm_max_correlation,
            min_energy=enrollment_config.gsm_min_channel_energy,
            customer_label=enrollment_config.gsm_customer_label,
            cc_label=enrollment_config.gsm_cc_label,
        )
        entries = filter_entries_by_phones(entries, selected_phones)
        if not entries:
            raise ValueError("No phone number selection matches enrollable speakers")
        handle.update(done=0, total=len(entries), current="Kayıt başlatılıyor…", phase="enroll")
        return serialize(
            enroll_batch(
                runtime.enrollment,
                entries,
                directory,
                progress_cb=partial(_checkpoint_advance, handle),
            )
        )
    except (EnrollmentValidationError, OSError, ValueError) as exc:
        handle.fail(str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        job_manager.finish(handle.job_id)


@router.post("/v1/data-sources/{source_id}/enroll")
def enroll_from_data_source(
    request: Request, source_id: str, payload: Annotated[dict[str, Any], Body()]
):
    state = request.app.state.service_state
    job_manager: JobManager = request.app.state.job_manager
    handle = job_manager.begin(
        "enroll", 0, "Envanter taranıyor…", phase="enroll", controllable=True, job_class="writer"
    )
    try:
        return enroll_data_source(
            current_services(state),
            request.app.state.data_sources,
            state.config,
            source_id,
            payload,
            handle,
        )
    except KeyError as exc:
        handle.fail(str(exc))
        raise HTTPException(status_code=404, detail="Data source is unavailable") from exc
    except (
        OSError,
        SpeakerRecognitionError,
        ValueError,
    ) as exc:
        handle.fail(str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        handle.fail(str(exc))
        raise
    finally:
        job_manager.finish(handle.job_id)


@router.post("/v1/process/enroll")
def enroll_detected_speaker(request: Request, payload: Annotated[dict[str, Any], Body()]):
    """Save one detected multi-speaker analysis speaker into the catalog.

    ``source`` points at the analyzed audio: a retained single-file upload
    (``{token}``), a retained folder-batch row (``{token, path}``) or an
    already-validated absolute server path inside the enrollment audio store
    or a registered folder source (``{path}``). The analysis pipeline is
    re-run deterministically and the matching speaker's clips are enrolled
    either as a brand-new person (``mode=newPerson``, auto id) or into an
    existing catalog entry (``mode=existing`` — the merge-into-person
    action, which adds references without deleting anything).
    """
    state = request.app.state.service_state
    source = payload.get("source")
    if not isinstance(source, dict):
        raise HTTPException(status_code=422, detail="source is required")
    speaker_label = str(payload.get("speakerLabel") or "").strip()
    if not speaker_label:
        raise HTTPException(status_code=422, detail="speakerLabel is required")
    mode = str(payload.get("mode") or "").strip()
    if mode not in ("newPerson", "existing"):
        raise HTTPException(status_code=422, detail="mode must be newPerson or existing")
    runtime = current_services(state)
    path = _resolve_process_source(request, source)
    try:
        extracted = runtime.pipeline.detected_speaker_clips(path, speaker_label)
    except KeyError:
        raise HTTPException(
            status_code=422,
            detail=f"No speaker labelled '{speaker_label}' was found in the analysis. "
            "Re-run the analysis if the result is stale.",
        ) from None
    except NoSpeechDetectedError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    clips = extracted["clips"]
    if not clips:
        raise HTTPException(status_code=422, detail="The selected speaker has no audio segments")
    sample_rate = extracted["sample_rate"]
    display_name = str(payload.get("displayName") or "").strip() or None
    generated = False
    speaker_id = ""
    try:
        with tempfile.TemporaryDirectory(prefix="sesatlas-enroll-") as temporary:
            # Concatenate the speaker's segments into a single record so the
            # enrollment VAD slices the whole utterance into proper
            # multi-reference windows, and the standard per-record and total
            # speech minimums produce clear validation messages.
            clip_paths: list[Path] = [Path(temporary) / "speaker.wav"]
            sf.write(
                clip_paths[0],
                np.concatenate([np.asarray(samples, dtype=np.float32) for samples in clips]),
                sample_rate,
            )
            if mode == "existing":
                speaker_id = str(payload.get("speakerId") or "").strip()
                if not speaker_id:
                    raise HTTPException(
                        status_code=422, detail="speakerId is required in existing mode"
                    )
                if not runtime.repository.has_speaker(speaker_id):
                    raise HTTPException(
                        status_code=404, detail=f"Enrolled speaker was not found: {speaker_id}"
                    )
                result = runtime.enrollment.enroll(
                    speaker_id,
                    clip_paths,
                    display_name,
                    apply_hard_filter=False,
                )
            else:
                label = display_name or speaker_label
                speaker_id = generate_unique_speaker_id(label, runtime.repository.has_speaker)
                result = runtime.enrollment.enroll(
                    speaker_id, clip_paths, label, apply_hard_filter=False
                )
                generated = True
    except EnrollmentValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    response = serialize(asdict(result))
    response["generatedId"] = generated
    response["clipCount"] = len(clips)
    return response
