"""Enrollment routes: uploads, batches, recordings, GSM folders and saves.

Reads runtime state from ``app.state`` rather than closing over the
composition root, matching the other routers under ``sa_app/api/routers/``.
"""

from __future__ import annotations

import tempfile
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from sa_app.api.helpers import (
    batch_upload_destination,
    ensure_allowed_data_path,
    temp_upload_file,
)
from sa_app.api.inference_executor import InferenceRequest
from sa_app.api.job_configs import (
    ApiDataSourceEnrollConfig,
    ApiEnrollmentBatchConfig,
    ApiEnrollmentRecordingConfig,
    ApiGsmEnrollConfig,
)
from sa_app.api.jobs import JobHandle, JobManager
from sa_app.api.runtime import current_services, execute_request
from sa_app.api.workflows import (
    _checkpoint_advance,
    _checkpoint_update,
)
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
from sa_speaker.enrollment import (
    BatchEnrollmentEntry,
    EnrollmentService,
    enroll_batch,
    entries_from_directory,
    entries_from_external_mapping,
    entries_from_manifest,
)
from sa_speaker.types import BatchEnrollmentResult, RecordingEnrollmentResult

router = APIRouter()

if TYPE_CHECKING:
    from sa_app.api.app import ServiceState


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
        if mode == "newPerson":
            label = (display_name or speaker_id or "").strip()
            if not label:
                raise HTTPException(
                    status_code=422,
                    detail="A display name or speaker id is required in newPerson mode",
                )
            req_speaker_id: str | None = None
            req_display: str | None = label
            req_mode = "newPerson"
        else:
            req_speaker_id = speaker_id
            req_display = display_name
            req_mode = "existing"
        payload = await run_in_threadpool(
            execute_request,
            state,
            InferenceRequest(
                operation="enroll",
                paths=tuple(str(path) for path in paths),
                speaker_id=req_speaker_id,
                display_name=req_display,
                mode=req_mode,
            ),
        )
        # The child owns the write in subprocess mode; reload so the parent's
        # in-memory catalog reflects the new speaker. Inline mode already
        # mutated the parent's index, so the reload is skipped there.
        if state.config.api.inference_executor != "inline":
            await run_in_threadpool(state.apply, state.config)
        return payload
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
    handle.set_config(
        ApiEnrollmentBatchConfig.model_construct(
            source_type=source_type,
            relative_paths=relative_paths,
            fixed_channel_index=fixed_channel_index,
            manifest_name=manifest_file.filename if manifest_file is not None else None,
            mapping_name=mapping_file.filename if mapping_file is not None else None,
        ).stored()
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

        handle.update(done=0, total=len(entries), current="Kayıt başlatılıyor…", phase="enroll")
        result = await run_in_threadpool(
            execute_request,
            state,
            InferenceRequest(
                operation="enroll_batch",
                directory=str(root),
                source_type=source_type,
                manifest_name=manifest_file.filename if manifest_file is not None else None,
                mapping_name=mapping_file.filename if mapping_file is not None else None,
                fixed_channel_index=fixed_channel_index,
            ),
            handle,
        )
        if state.config.api.inference_executor != "inline":
            await run_in_threadpool(state.apply, state.config)
        return result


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
    handle.set_config(
        ApiEnrollmentRecordingConfig.model_construct(
            recording_id=recording_id,
            display_name=display_name,
            file_name=audio_file.filename,
        ).stored()
    )
    try:
        async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
            effective_id = (recording_id or "").strip() or Path(audio_file.filename or "").stem
            if not effective_id:
                raise HTTPException(status_code=422, detail="recording_id is required")
            result = await run_in_threadpool(
                execute_request,
                state,
                InferenceRequest(
                    operation="enroll_recording",
                    path=str(path),
                    recording_id=effective_id,
                    display_name=display_name,
                ),
                handle,
            )
            if state.config.api.inference_executor != "inline":
                await run_in_threadpool(state.apply, state.config)
            return result
    except (EnrollmentValidationError, SpeakerRecognitionError) as exc:
        handle.fail(str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        handle.fail(str(exc))
        raise
    finally:
        job_manager.finish(handle.job_id)


@router.post("/v1/enrollment/gsm-analyze")
async def gsm_analyze_endpoint(request: Request, payload: Annotated[dict[str, Any], Body()]):
    """Categorize GSM recordings (channel sides or filename direction terms)."""
    state = request.app.state.service_state
    try:
        directory = ensure_allowed_data_path(
            str(payload.get("directory", "")), state.config.api.allowed_data_roots
        )
        raw_output = str(payload.get("csvOutput", "") or "").strip()
        csv_output: str | None = None
        if raw_output:
            csv_output = str(
                ensure_allowed_data_path(raw_output, state.config.api.allowed_data_roots)
            )
        payload_result = await run_in_threadpool(
            execute_request,
            state,
            InferenceRequest(
                operation="gsm_analyze",
                directory=str(directory),
                csv_output=csv_output,
            ),
        )
        if state.config.api.inference_executor != "inline":
            await run_in_threadpool(state.apply, state.config)
        return payload_result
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
    handle.set_config(
        ApiGsmEnrollConfig.model_construct(
            directory=str(payload.get("directory", "")),
            split=bool(payload.get("split", False)),
            phone_numbers=[str(item) for item in payload.get("phoneNumbers", []) if str(item)],
        ).stored()
    )
    try:
        result = execute_request(
            state,
            InferenceRequest(
                operation="gsm_enroll",
                directory=str(payload.get("directory", "")),
                payload=payload,
            ),
            handle=handle,
        )
        if state.config.api.inference_executor != "inline":
            state.apply(state.config)
        return result
    except (EnrollmentValidationError, OSError, ValueError) as exc:
        handle.fail(str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        handle.fail(str(exc))
        raise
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
    handle.set_config(
        ApiDataSourceEnrollConfig.model_construct(source_id=source_id, payload=payload).stored()
    )
    try:
        result = execute_request(
            state,
            InferenceRequest(
                operation="enroll_data_source",
                source_id=source_id,
                payload=payload,
            ),
            handle=handle,
        )
        if state.config.api.inference_executor != "inline":
            state.apply(state.config)
        return result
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
async def enroll_detected_speaker(request: Request, payload: Annotated[dict[str, Any], Body()]):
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
    display_name = str(payload.get("displayName") or "").strip() or None
    path = _resolve_process_source(request, source)
    if mode == "existing":
        speaker_id = str(payload.get("speakerId") or "").strip()
        if not speaker_id:
            raise HTTPException(status_code=422, detail="speakerId is required in existing mode")
        if not current_services(state).repository.has_speaker(speaker_id):
            raise HTTPException(
                status_code=404, detail=f"Enrolled speaker was not found: {speaker_id}"
            )
    else:
        speaker_id = ""
    try:
        result_payload = await run_in_threadpool(
            execute_request,
            state,
            InferenceRequest(
                operation="enroll_detected",
                path=str(path),
                speaker_id=speaker_id if mode == "existing" else None,
                display_name=display_name,
                mode=mode,
                speaker_label=speaker_label,
            ),
        )
    except (EnrollmentValidationError, NoSpeechDetectedError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if state.config.api.inference_executor != "inline":
        await run_in_threadpool(state.apply, state.config)
    return result_payload
