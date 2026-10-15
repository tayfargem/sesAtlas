"""Data source routes: registration, inventory, browsing and library listing.

Reads the registry and runtime state from ``app.state`` rather than closing
over the composition root, matching the other routers under
``sa_app/api/routers/``.
"""

from __future__ import annotations

import sqlite3
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import FileResponse

from sa_app.api.helpers import ensure_allowed_data_path
from sa_app.api.local_path_picker import DialogBusyError, select_local_path
from sa_app.api.playback import audio_media_type
from sa_app.api.runtime import current_services
from sa_app.api.source_inventory import available_data_sources, directory_entries
from sa_app.data_source_analysis import (
    collect_recording_measures,
    evaluate_registration_thresholds,
    summarize_recording_distributions,
)
from sa_app.data_sources import (
    AUDIO_SUFFIXES,
    collect_speakers,
    compile_speaker_pattern,
    database_inventory,
    detect_folder_layout,
)
from sa_core.exceptions import SpeakerRecognitionError
from sa_speaker.enrollment import gsm_inventory

router = APIRouter()


@router.get("/v1/data-sources")
def list_data_sources(request: Request):
    state = request.app.state.service_state
    data_sources = request.app.state.data_sources
    return {"sources": available_data_sources(data_sources, state.config)}


@router.get("/v1/data-sources/{source_id}/inventory")
def data_source_inventory(request: Request, source_id: str):
    state = request.app.state.service_state
    data_sources = request.app.state.data_sources
    if source_id == "active-database":
        return {
            "sourceId": source_id,
            "sourceType": "database",
            "items": database_inventory(state.config.paths.database.expanduser()),
        }
    try:
        source = data_sources.get(source_id)
        ensure_allowed_data_path(source["path"], state.config.api.allowed_data_roots)
        if source["sourceType"] == "folder" and source.get("folderLayout") == "gsm":
            runtime = current_services(state)
            enrollment_config = state.config.enrollment
            phones, warnings = gsm_inventory(
                Path(source["path"]),
                preprocessor=runtime.enrollment.preprocessor,
                vad=runtime.enrollment.vad,
                use_channel_sides=enrollment_config.gsm_use_channel_sides,
                extract_roles=enrollment_config.gsm_extract_roles,
            )
            if enrollment_config.gsm_use_channel_sides:
                items = [
                    {
                        "speakerId": f"{item['phone']}_left_{item['leftRole']}",
                        "fileCount": item["validCount"],
                    }
                    for item in phones
                ] + [
                    {
                        "speakerId": f"{item['phone']}_right_{item['rightRole']}",
                        "fileCount": item["validCount"],
                    }
                    for item in phones
                ]
            else:
                items = [
                    {
                        "speakerId": f"{item['phone']}_{role}",
                        "fileCount": item["validCount"],
                    }
                    for item in phones
                    for role in item.get("extractedRoles", [])
                ]
            return {
                "sourceId": source_id,
                "sourceType": source["sourceType"],
                "folderLayout": "gsm",
                "phones": phones,
                "warnings": warnings,
                "items": items,
            }
        return {
            "sourceId": source_id,
            "sourceType": source["sourceType"],
            "folderLayout": source.get("folderLayout") or "flat",
            "items": data_sources.inventory(source_id),
        }
    except (
        KeyError,
        OSError,
        SpeakerRecognitionError,
        ValueError,
        sqlite3.DatabaseError,
    ) as exc:
        raise HTTPException(status_code=404, detail="Data source is unavailable") from exc


@router.get("/v1/data-sources/{source_id}/analysis")
def data_source_analysis(request: Request, source_id: str):
    """Duration/size distributions and registration cut-off hit-rates."""
    state = request.app.state.service_state
    data_sources = request.app.state.data_sources
    try:
        source = data_sources.get(source_id)
        if source["sourceType"] != "folder":
            raise ValueError("Analysis is only available for folder sources")
        ensure_allowed_data_path(source["path"], state.config.api.allowed_data_roots)
        measures = collect_recording_measures(
            Path(source["path"]), data_sources.speaker_pattern(source_id)
        )
        effective = state.config.enrollment.effective_audio_config(state.config.audio)
        return {
            "sourceId": source_id,
            "summary": summarize_recording_distributions(measures),
            "thresholds": evaluate_registration_thresholds(
                measures,
                min_file_duration_seconds=effective.min_file_duration_seconds,
                min_file_size_bytes=effective.min_file_size_bytes,
                max_duration_seconds=effective.max_duration_seconds,
                over_duration_policy=effective.over_duration_policy,
                analysis_window_origin=effective.analysis_window_origin,
                analysis_window_seconds=effective.analysis_window_seconds,
            ),
        }
    except (KeyError, OSError, ValueError, sqlite3.DatabaseError) as exc:
        raise HTTPException(status_code=404, detail="Data source is unavailable") from exc


@router.get("/v1/data-sources/{source_id}/files")
def list_data_source_files(request: Request, source_id: str):
    state = request.app.state.service_state
    data_sources = request.app.state.data_sources
    try:
        source = data_sources.get(source_id)
        ensure_allowed_data_path(source["path"], state.config.api.allowed_data_roots)
        if source["sourceType"] != "folder":
            raise HTTPException(
                status_code=422,
                detail="Audio files can only be listed from folder sources",
            )
        return {
            "sourceId": source_id,
            "sourceType": source["sourceType"],
            "items": data_sources.inventory(source_id),
        }
    except (KeyError, OSError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Data source is unavailable") from exc


@router.get("/v1/data-sources/{source_id}/audio")
def stream_data_source_audio(request: Request, source_id: str, path: Annotated[str, Query()]):
    state = request.app.state.service_state
    data_sources = request.app.state.data_sources
    try:
        source = data_sources.get(source_id)
        ensure_allowed_data_path(source["path"], state.config.api.allowed_data_roots)
        resolved = data_sources.resolve_audio(source_id, path)
        media_type = audio_media_type(resolved.suffix)
        return FileResponse(
            resolved,
            media_type=media_type,
            filename=resolved.name,
            headers={"Accept-Ranges": "bytes"},
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Data source is unavailable") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/v1/data-sources")
def add_data_source(request: Request, payload: Annotated[dict[str, Any], Body()]):
    state = request.app.state.service_state
    data_sources = request.app.state.data_sources
    raw_path = str(payload.get("path", "")).strip()
    if not raw_path:
        raise HTTPException(status_code=422, detail="path is required")
    speaker_pattern = str(payload.get("speakerIdPattern") or "").strip()
    try:
        allowed_path = ensure_allowed_data_path(raw_path, state.config.api.allowed_data_roots)
        source = data_sources.add(
            str(payload.get("name", "")),
            allowed_path,
            str(payload.get("sourceType", "")),
            speaker_id_pattern=speaker_pattern or None,
            folder_layout=payload.get("folderLayout"),
        )
    except (OSError, ValueError, sqlite3.DatabaseError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "ADDED", "source": source}


@router.get("/v1/data-sources/preview-speakers")
def preview_data_source_speakers(
    request: Request,
    path: Annotated[str, Query()],
    pattern: Annotated[str, Query()] = "",
    layout: Annotated[str, Query()] = "auto",
) -> dict[str, Any]:
    state = request.app.state.service_state
    try:
        allowed_path = ensure_allowed_data_path(path, state.config.api.allowed_data_roots)
        requested_layout = str(layout or "auto").strip().lower()
        if requested_layout not in {"flat", "gsm", "owner", "auto"}:
            raise ValueError("layout must be one of: flat, gsm, owner, auto")
        detection: dict[str, Any] | None = None
        if requested_layout == "auto":
            detection = detect_folder_layout(allowed_path)
            requested_layout = str(detection["layout"])
        if requested_layout == "gsm":
            runtime = current_services(state)
            enrollment_config = state.config.enrollment
            phones, warnings = gsm_inventory(
                allowed_path,
                preprocessor=runtime.enrollment.preprocessor,
                vad=runtime.enrollment.vad,
                use_channel_sides=enrollment_config.gsm_use_channel_sides,
                extract_roles=enrollment_config.gsm_extract_roles,
            )
            if enrollment_config.gsm_use_channel_sides:
                speakers = [
                    {
                        "speakerId": f"{item['phone']}_left_{item['leftRole']}",
                        "fileCount": item["validCount"],
                    }
                    for item in phones
                ] + [
                    {
                        "speakerId": f"{item['phone']}_right_{item['rightRole']}",
                        "fileCount": item["validCount"],
                    }
                    for item in phones
                ]
            else:
                speakers = [
                    {
                        "speakerId": f"{item['phone']}_{role}",
                        "fileCount": item["validCount"],
                    }
                    for item in phones
                    for role in item.get("extractedRoles", [])
                ]
            return {
                "path": str(allowed_path),
                "speakerIdPattern": pattern,
                "layout": "gsm",
                "detection": detection,
                "phones": phones,
                "warnings": warnings,
                "speakers": speakers,
                "ignoredFolders": [],
            }
        compiled = compile_speaker_pattern(pattern or None)
        groups, ignored = collect_speakers(allowed_path, compiled)
    except (OSError, SpeakerRecognitionError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "path": str(allowed_path),
        "speakerIdPattern": pattern,
        "layout": requested_layout,
        "detection": detection,
        "speakers": [
            {"speakerId": speaker_id, "fileCount": len(files)}
            for speaker_id, files in sorted(groups.items())
        ],
        "ignoredFolders": ignored,
    }


@router.post("/v1/data-sources/select-path")
def select_data_source_path(request: Request, payload: Annotated[dict[str, Any], Body()]):
    state = request.app.state.service_state
    if not state.config.api.allow_local_file_dialog:
        raise HTTPException(status_code=403, detail="Local file dialog is disabled")
    try:
        selected_path = select_local_path(
            str(payload.get("sourceType", "folder")),
            str(payload.get("currentPath", "")),
        )
        if selected_path is not None:
            selected_path = ensure_allowed_data_path(
                selected_path, state.config.api.allowed_data_roots
            )
    except DialogBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "status": "SELECTED" if selected_path is not None else "CANCELLED",
        "path": str(selected_path) if selected_path is not None else None,
    }


@router.get("/v1/data-sources/browse")
def browse_data_source_paths(
    request: Request,
    sourceType: Annotated[str, Query()] = "folder",
    path: Annotated[str, Query()] = "",
) -> dict[str, Any]:
    state = request.app.state.service_state
    if sourceType not in {"folder", "database"}:
        raise HTTPException(status_code=422, detail="sourceType must be 'folder' or 'database'")
    roots = [item.expanduser().resolve() for item in state.config.api.allowed_data_roots]

    def entry(item: Path) -> dict[str, str]:
        return {"name": item.name or str(item), "path": str(item)}

    if not path.strip():
        return {
            "sourceType": sourceType,
            "path": None,
            "parent": None,
            "directories": [entry(root) for root in roots],
            "files": [],
        }
    target = Path(path).expanduser().resolve()
    if not any(target == root or target.is_relative_to(root) for root in roots):
        raise HTTPException(
            status_code=422,
            detail="Data source path is outside api.allowed_data_roots",
        )
    if not target.is_dir():
        raise HTTPException(status_code=422, detail=f"Directory does not exist: {target}")
    try:
        entries = directory_entries(target)
    except OSError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    directories = [item for item in entries if item["kind"] == "directory"]
    files = [item for item in entries if item["kind"] == "file"]
    parent = None
    if all(target != root for root in roots):
        above = target.parent
        if any(above == root or above.is_relative_to(root) for root in roots):
            parent = str(above)
    return {
        "sourceType": sourceType,
        "path": str(target),
        "parent": parent,
        "directories": directories,
        "files": files,
    }


@router.patch("/v1/data-sources/{source_id}")
def update_data_source(
    request: Request, source_id: str, payload: Annotated[dict[str, Any], Body()]
):
    state = request.app.state.service_state
    data_sources = request.app.state.data_sources
    try:
        raw_path = payload.get("path")
        if raw_path is not None and not str(raw_path).strip():
            raise ValueError("path cannot be empty")
        allowed_path = (
            ensure_allowed_data_path(str(raw_path).strip(), state.config.api.allowed_data_roots)
            if raw_path is not None
            else None
        )
        raw_pattern = payload.get("speakerIdPattern")
        pattern_changed = "speakerIdPattern" in payload
        source = data_sources.update(
            source_id,
            name=payload.get("name"),
            path=(allowed_path),
            source_type=payload.get("sourceType"),
            enabled=payload.get("enabled"),
            refresh=bool(payload.get("refresh", False)),
            speaker_id_pattern=(
                str(raw_pattern).strip() or None if raw_pattern is not None else None
            ),
            pattern_changed=pattern_changed,
            folder_layout=payload.get("folderLayout"),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Data source was not found") from exc
    except (OSError, ValueError, sqlite3.DatabaseError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "UPDATED", "source": source}


@router.delete("/v1/data-sources/{source_id}")
def delete_data_source(request: Request, source_id: str):
    data_sources = request.app.state.data_sources
    try:
        data_sources.delete(source_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Data source was not found") from exc
    return {"status": "DELETED"}


@router.get("/v1/library/recordings")
def library_recordings(request: Request):
    """Retained reference recordings of the enrolled speaker library.

    The enrollment audio store keeps one folder per speaker
    (``sha256(speaker_id)[:24]``) with a subfolder per embedding model; only
    speakers that still have at least one retained audio file are listed.
    """
    state = request.app.state.service_state
    store_root = state.config.paths.enrollment.resolve()
    speakers: list[dict[str, Any]] = []
    for row in current_services(state).repository.list_speakers(include_inactive=False):
        external_id = str(row["external_id"])
        folder = store_root / sha256(external_id.encode("utf-8")).hexdigest()[:24]
        if not folder.is_dir():
            continue
        recordings = [
            {"path": str(path), "model": model_dir.name}
            for model_dir in sorted(item for item in folder.iterdir() if item.is_dir())
            for path in sorted(
                item
                for item in model_dir.rglob("*")
                if item.is_file() and item.suffix.lower() in AUDIO_SUFFIXES
            )
        ]
        if recordings:
            speakers.append(
                {
                    "speakerId": external_id,
                    "displayName": row.get("display_name"),
                    "recordings": recordings,
                }
            )
    speakers.sort(key=lambda item: item["speakerId"])
    return {
        "storeReferenceAudio": state.config.enrollment.store_reference_audio,
        "root": str(store_root),
        "speakers": speakers,
    }
