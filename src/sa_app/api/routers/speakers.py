"""Speaker catalog routes: listing, merging, tagging and reference control.

Reads runtime state from ``app.state`` rather than closing over the
composition root, matching the other routers under ``sa_app/api/routers/``.
"""

from __future__ import annotations

from contextlib import suppress
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Query, Request

from sa_app.api.runtime import current_services
from sa_app.api.serializers import serialize, serialize_reference
from sa_core.exceptions import (
    EnrollmentValidationError,
    SpeakerNotFoundError,
)
from sa_speaker.config import (
    compute_fingerprint,
    extract_extraction_config,
)
from sa_speaker.enrollment.coherence import (
    ALL_CHECKS,
    build_coherence_report,
    current_extraction_fingerprint,
    extraction_config_diff,
    mismatched_speaker_ids,
)
from sa_speaker.enrollment.dedup import (
    detect_duplicates,
    merge_cluster,
)

router = APIRouter()


@router.get("/v1/speakers")
def list_speakers(
    request: Request,
    includeInactive: Annotated[bool, Query()] = False,
):
    runtime = current_services(request.app.state.service_state)
    rows = runtime.repository.list_speakers(include_inactive=includeInactive)
    stats = runtime.repository.list_speaker_model_stats()
    current_fingerprint = compute_fingerprint(extract_extraction_config(runtime.config))
    speakers = []
    for row in rows:
        item = serialize(row)
        item["models"] = [
            {
                "modelKey": entry["model_key"],
                "dimension": entry["dimension"],
                "profileCount": entry["profile_count"],
                "referenceCount": entry["reference_count"],
            }
            for entry in stats.get(row["external_id"], [])
        ]
        speaker_fingerprints = set()
        for ref in runtime.repository.list_references(
            runtime.embedder.model_key, row["external_id"], active_only=True
        ):
            if ref.config_fingerprint:
                speaker_fingerprints.add(ref.config_fingerprint)
        has_mismatch = bool(speaker_fingerprints and speaker_fingerprints - {current_fingerprint})
        item["configMismatch"] = has_mismatch
        speakers.append(item)
    return {"speakers": speakers}


@router.get("/v1/speakers/config-status")
def config_status(request: Request):
    """Return current extraction config and mismatch summary."""
    runtime = current_services(request.app.state.service_state)
    fingerprint = current_extraction_fingerprint(runtime.config)
    mismatched_speakers = mismatched_speaker_ids(
        runtime.repository, runtime.embedder.model_key, fingerprint
    )
    return {
        "currentConfig": extract_extraction_config(runtime.config),
        "currentFingerprint": fingerprint,
        "mismatchedSpeakerCount": len(mismatched_speakers),
        "mismatchedSpeakerIds": mismatched_speakers,
    }


@router.get("/v1/coherence")
def coherence_report(
    request: Request,
    checks: Annotated[str | None, Query()] = None,
    minActiveReferences: Annotated[int, Query(ge=1)] = 2,
):
    """Shared catalog-coherence report.

    Consumed by the library management UI and by simple one-off queries,
    so both always see the same health data.
    """
    runtime = current_services(request.app.state.service_state)
    selected: set[str] | None = None
    if checks:
        selected = {name.strip() for name in checks.split(",") if name.strip()}
        unknown = selected - ALL_CHECKS
        if unknown:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown coherence check(s): {', '.join(sorted(unknown))}",
            )
    return build_coherence_report(
        runtime.repository,
        runtime.search,
        runtime.config,
        model_key=runtime.embedder.model_key,
        checks=selected,
        min_active_references=minActiveReferences,
    )


@router.post("/v1/speakers/bulk")
def bulk_speakers(request: Request, payload: Annotated[dict[str, Any], Body()]):
    action = str(payload.get("action", ""))
    if action not in ("delete", "restore"):
        raise HTTPException(status_code=422, detail="action must be delete or restore")
    speaker_ids = payload.get("speakerIds")
    if not isinstance(speaker_ids, list) or not speaker_ids:
        raise HTTPException(status_code=422, detail="speakerIds must be a non-empty list")
    speaker_ids = [str(item) for item in speaker_ids]
    runtime = current_services(request.app.state.service_state)
    repository = runtime.repository
    known = {row["external_id"] for row in repository.list_speakers(include_inactive=True)}
    missing = [item for item in speaker_ids if item not in known]
    if missing:
        raise HTTPException(status_code=404, detail=f"Unknown speaker ids: {', '.join(missing)}")

    def mutate() -> dict[str, Any]:
        changed = repository.set_speakers_active(speaker_ids, active=action == "restore")
        runtime.enrollment.rebuild_search_index()
        return {
            "status": "DELETED" if action == "delete" else "RESTORED",
            "changed": serialize(changed),
            "unchanged": [item for item in speaker_ids if item not in changed],
        }

    return request.app.state.catalog_gate.run(
        mutate, accept_benchmark_risk=bool(payload.get("acceptBenchmarkRisk", False))
    )


@router.post("/v1/speakers/merge")
def merge_speakers(request: Request, payload: Annotated[dict[str, Any], Body()]):
    source_id = str(payload.get("sourceId", "")).strip()
    target_id = str(payload.get("targetId", "")).strip()
    if not source_id or not target_id:
        raise HTTPException(status_code=422, detail="sourceId and targetId are required")
    runtime = current_services(request.app.state.service_state)
    repository = runtime.repository

    def mutate() -> dict[str, Any]:
        try:
            summary = repository.merge_speakers(source_id, target_id)
        except SpeakerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            for model_key in summary["model_keys"]:
                repository.select_active_references(
                    target_id,
                    model_key,
                    limit=runtime.enrollment.config.max_active_references,
                    quality_weight=(runtime.enrollment.config.quality_selection_weight),
                    diversity_weight=(runtime.enrollment.config.diversity_selection_weight),
                )
        except SpeakerNotFoundError:
            pass
        runtime.enrollment.rebuild_search_index()
        profile = None
        with suppress(SpeakerNotFoundError):
            profile = repository.get_profile(target_id, runtime.embedder.model_key)
        return {
            "status": "MERGED",
            "targetId": target_id,
            "summary": serialize(summary),
            "activeReferenceCount": profile.reference_count if profile else 0,
        }

    return request.app.state.catalog_gate.run(
        mutate, accept_benchmark_risk=bool(payload.get("acceptBenchmarkRisk", False))
    )


@router.get("/v1/speakers/duplicates")
def speaker_duplicates(request: Request):
    """Cross-check the catalog for near-identical speakers (merge support).

    Thin wrapper over the shared coherence report: the library Bütünlük
    tab and simple queries consume the same duplicates check from
    ``/v1/coherence``.
    """
    runtime = current_services(request.app.state.service_state)
    report = build_coherence_report(
        runtime.repository,
        runtime.search,
        runtime.config,
        model_key=runtime.embedder.model_key,
        checks={"duplicates"},
    )
    return report["checks"]["duplicates"]


@router.post("/v1/speakers/duplicates/auto-merge")
def speaker_duplicates_auto_merge(request: Request, payload: Annotated[dict[str, Any], Body()]):
    """Merge every duplicate cluster (or only the requested canonical ids)."""
    state = request.app.state.service_state
    management = state.config.speaker_management
    runtime = current_services(state)
    if not management.dedup_enabled or not state.config.search.enabled:
        raise HTTPException(status_code=503, detail="Duplicate detection is disabled")
    requested = {str(item).strip() for item in payload.get("canonicalIds", []) if str(item).strip()}
    profiles = runtime.repository.list_profiles(runtime.embedder.model_key)
    references = runtime.repository.list_references(runtime.embedder.model_key)
    clusters, _suggestions = detect_duplicates(profiles, references, runtime.search, management)
    selected = [c for c in clusters if not requested or c.canonical_id in requested]
    if not selected:
        return {
            "status": "NO_DUPLICATES",
            "clusterCount": 0,
            "movedReferenceCount": 0,
            "mergedClusters": [],
        }

    def mutate() -> dict[str, Any]:
        merged: list[dict] = []
        total_moved = 0
        for cluster in selected:
            try:
                summary = merge_cluster(
                    runtime.repository,
                    cluster,
                    max_active_references=runtime.enrollment.config.max_active_references,
                    quality_weight=runtime.enrollment.config.quality_selection_weight,
                    diversity_weight=runtime.enrollment.config.diversity_selection_weight,
                )
            except SpeakerNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            merged.append(summary)
            total_moved += summary["movedReferenceCount"]
        runtime.enrollment.rebuild_search_index()
        return {
            "status": "MERGED",
            "clusterCount": len(merged),
            "movedReferenceCount": total_moved,
            "mergedClusters": merged,
        }

    return request.app.state.catalog_gate.run(
        mutate, accept_benchmark_risk=bool(payload.get("acceptBenchmarkRisk", False))
    )


@router.patch("/v1/speakers/{speaker_id}")
def rename_speaker(request: Request, speaker_id: str, payload: Annotated[dict[str, Any], Body()]):
    if "displayName" not in payload:
        raise HTTPException(status_code=422, detail="displayName is required")
    display_name = payload.get("displayName")
    if display_name is not None and not str(display_name).strip():
        raise HTTPException(status_code=422, detail="displayName cannot be empty")
    try:
        speaker = current_services(request.app.state.service_state).repository.update_display_name(
            speaker_id,
            str(display_name).strip() if display_name is not None else None,
        )
    except SpeakerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "UPDATED", "speaker": serialize(speaker)}


@router.post("/v1/speakers/{speaker_id}/tag")
def tag_speaker(request: Request, speaker_id: str, payload: Annotated[dict[str, Any], Body()]):
    speaker_type = str(payload.get("type", "")).strip().upper()
    if speaker_type not in {"HUMAN", "ROBOT"}:
        raise HTTPException(status_code=422, detail="type must be HUMAN or ROBOT")
    try:
        speaker = current_services(request.app.state.service_state).repository.set_speaker_type(
            speaker_id, speaker_type
        )
    except SpeakerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "UPDATED", "speaker": serialize(speaker)}


@router.post("/v1/speakers/{speaker_id}/restore", status_code=204)
def restore_speaker(
    request: Request,
    speaker_id: str,
    acceptBenchmarkRisk: Annotated[bool, Query()] = False,
):
    runtime = current_services(request.app.state.service_state)

    def mutate() -> None:
        try:
            runtime.repository.restore_speaker(speaker_id)
        except SpeakerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        runtime.enrollment.rebuild_search_index()
        return None

    request.app.state.catalog_gate.run(mutate, accept_benchmark_risk=acceptBenchmarkRisk)
    return None


@router.get("/v1/speakers/{speaker_id}")
def get_speaker(request: Request, speaker_id: str, includeInactive: bool = False):
    """One speaker: identity, per-model profiles, references and settings.

    Reads the database only — no file access — so it costs what the repository
    costs. An inactive speaker is returned when ``includeInactive`` is set,
    because a soft-deleted speaker is worth inspecting before a merge or restore
    decision.
    """
    runtime = current_services(request.app.state.service_state)
    repository = runtime.repository
    try:
        record = repository.speaker_record(speaker_id)
    except SpeakerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not includeInactive and not record.get("active"):
        raise HTTPException(status_code=404, detail=f"Speaker '{speaker_id}' was not found")
    model_key = runtime.embedder.model_key
    references = repository.list_references(model_key, speaker_id, active_only=False)
    profiles = [
        {
            "modelKey": profile.model_key,
            "dimension": profile.dimension,
            "referenceCount": profile.reference_count,
            "createdAt": profile.created_at,
            "updatedAt": profile.updated_at,
            "isActiveModel": profile.model_key == model_key,
        }
        for profile in repository.list_profiles(model_key)
        if profile.speaker_id == speaker_id
    ]
    current_config = extract_extraction_config(runtime.config)
    current_fingerprint = compute_fingerprint(current_config)
    # The settings the newest reference was enrolled under are what the speaker
    # actually holds; older references may differ, so each carries its own too.
    newest = max(references, key=lambda item: item.internal_id, default=None)
    stored_config = newest.extraction_config if newest is not None else None
    diff = extraction_config_diff(stored_config, current_config)
    return {
        "speaker": {
            "speakerId": record["external_id"],
            "displayName": record["display_name"],
            "speakerType": record["speaker_type"],
            "active": bool(record["active"]),
            "createdAt": record["created_at"],
            "updatedAt": record["updated_at"],
        },
        "activeModelKey": model_key,
        "profiles": profiles,
        "references": [serialize_reference(item) for item in references],
        "settings": {
            "stored": stored_config,
            "storedFingerprint": newest.config_fingerprint if newest is not None else None,
            "current": current_config,
            "currentFingerprint": current_fingerprint,
            "mismatch": bool(diff) and any(not item["matches"] for item in diff),
            "diff": diff,
        },
    }


@router.get("/v1/speakers/{speaker_id}/runs")
def list_speaker_runs(request: Request, speaker_id: str):
    """Enrollment runs that touched a speaker, with their settings and skips.

    The catalog records what a speaker is; this is the record of the runs that
    built it, so "why is this profile thin" has an answer once the job that
    produced it is gone.
    """
    runtime = current_services(request.app.state.service_state)
    repository = runtime.repository
    try:
        repository.speaker_record(speaker_id)
    except SpeakerNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    runs = []
    for run in repository.list_runs_for_speaker(speaker_id):
        outcome = repository.list_run_outcome(run.id, speaker_id)
        runs.append(
            {
                "runId": run.id,
                "createdAt": run.created_at,
                "sourceKind": run.source_kind,
                "dataSourceId": run.data_source_id,
                "dataSourceName": run.data_source_name,
                "modelKey": run.model_key,
                "settings": run.settings,
                "status": outcome.status if outcome else None,
                "isNew": outcome.is_new if outcome else False,
                "fileCount": outcome.file_count if outcome else 0,
                "speechDurationSeconds": (outcome.speech_duration_seconds if outcome else None),
            }
        )
    return {
        "speakerId": speaker_id,
        "runs": runs,
        "warnings": [
            {
                "runId": warning.run_id,
                "sourceName": warning.source_name,
                "reason": warning.reason,
                "createdAt": warning.created_at,
            }
            for warning in repository.list_run_warnings(speaker_id)
        ],
    }


@router.get("/v1/speakers/{speaker_id}/references")
def list_speaker_references(request: Request, speaker_id: str):
    runtime = current_services(request.app.state.service_state)
    references = runtime.repository.list_references(
        runtime.embedder.model_key, speaker_id, active_only=False
    )
    return {"references": [serialize_reference(item) for item in references]}


@router.delete("/v1/speakers/{speaker_id}/references/{reference_id}")
def delete_speaker_reference(
    request: Request,
    speaker_id: str,
    reference_id: int,
    acceptBenchmarkRisk: Annotated[bool, Query()] = False,
):
    def mutate() -> dict[str, Any]:
        try:
            summary = current_services(request.app.state.service_state).enrollment.remove_reference(
                speaker_id, reference_id
            )
        except EnrollmentValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except SpeakerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"status": "DELETED", **summary}

    return request.app.state.catalog_gate.run(mutate, accept_benchmark_risk=acceptBenchmarkRisk)


@router.delete("/v1/speakers/{speaker_id}", status_code=204)
def delete_speaker(
    request: Request,
    speaker_id: str,
    acceptBenchmarkRisk: Annotated[bool, Query()] = False,
):
    runtime = current_services(request.app.state.service_state)

    def mutate() -> None:
        runtime.repository.delete_speaker(speaker_id)
        runtime.enrollment.rebuild_search_index()
        return None

    request.app.state.catalog_gate.run(mutate, accept_benchmark_risk=acceptBenchmarkRisk)
    return None


@router.post("/v1/speakers/{speaker_id}/purge")
def purge_speaker(
    request: Request,
    speaker_id: str,
    acceptBenchmarkRisk: Annotated[bool, Query()] = False,
):
    """Hard-delete a speaker and every stored trace of it.

    Unlike ``DELETE /v1/speakers/{speaker_id}`` (a soft delete that keeps the
    rows for restore), this removes profiles, references, sample metadata, run
    history and retained reference audio. Irreversible; intended for
    data-destruction requests such as a "right to be forgotten". The response
    summarizes what was removed so the erasure can be recorded.
    """

    def mutate() -> dict[str, Any]:
        try:
            summary = current_services(request.app.state.service_state).enrollment.purge_speaker(
                speaker_id
            )
        except SpeakerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"status": "PURGED", **summary}

    return request.app.state.catalog_gate.run(mutate, accept_benchmark_risk=acceptBenchmarkRisk)


@router.post("/v1/index/rebuild")
def rebuild_index(request: Request, acceptBenchmarkRisk: Annotated[bool, Query()] = False):
    runtime = current_services(request.app.state.service_state)

    def mutate() -> dict[str, Any]:
        runtime.enrollment.rebuild_search_index()
        profiles = runtime.repository.list_profiles(runtime.embedder.model_key)
        references = runtime.repository.list_references(runtime.embedder.model_key)
        return {
            "status": "REBUILT",
            "modelKey": runtime.embedder.model_key,
            "vectorCount": len(profiles),
            "referenceVectorCount": len(references) if references else len(profiles),
            "catalogRevision": runtime.repository.catalog_revision,
        }

    return request.app.state.catalog_gate.run(mutate, accept_benchmark_risk=acceptBenchmarkRisk)
