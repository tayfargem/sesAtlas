import json
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import ValidationError

from speaker_recognition.config import ApplicationConfig

router = APIRouter(prefix="/v1", tags=["config"])


def _validated_config(payload: dict[str, Any]) -> ApplicationConfig:
    try:
        return ApplicationConfig.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422, detail=exc.errors(include_url=False, include_context=False)
        ) from exc  # noqa: E501


@router.get("/config")
def get_configuration(request: Request):
    state = request.app.state.service_state
    return {"status": "ACTIVE", "config": state.config.model_dump(mode="json")}


@router.post("/config/validate")
def validate_configuration(payload: Annotated[dict[str, Any], Body()]):
    cfg = _validated_config(payload)
    return {"status": "VALID", "config": cfg.model_dump(mode="json")}


@router.post("/config/apply")
def apply_configuration(payload: Annotated[dict[str, Any], Body()], request: Request):
    state = request.app.state.service_state
    config_value = _validated_config(payload)
    previous_model = state.services.embedder.model_key if state.services is not None else None
    runtime = state.apply(config_value)
    profile_count = len(runtime.repository.list_profiles(runtime.embedder.model_key))
    return {
        "status": "APPLIED",
        "transaction": {"runtime": "COMMITTED", "configurationFile": "NOT_REQUESTED"},
        "components": {
            "embedding": runtime.embedder.model_key,
            "device": getattr(runtime.embedder, "device", "cpu"),
            "search": config_value.search.backend,
            "database": str(config_value.paths.database),
        },
        "modelChanged": previous_model is not None and previous_model != runtime.embedder.model_key,
        "profileCount": profile_count,
        "requiresEnrollment": profile_count == 0,
        "config": config_value.model_dump(mode="json"),
    }


@router.post("/config/save")
def save_configuration(payload: Annotated[dict[str, Any], Body()], request: Request):
    state = request.app.state.service_state
    config_value = _validated_config(payload)
    previous_model = state.services.embedder.model_key if state.services is not None else None
    destination = Path(".gui-local.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".json.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(config_value.model_dump(mode="json"), handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        runtime = state.apply(config_value)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    try:
        temporary.replace(destination)
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "message": str(exc),
                "transaction": {"runtime": "COMMITTED", "configurationFile": "FAILED"},
            },
        ) from exc  # noqa: E501
    return {
        "status": "SAVED_AND_APPLIED",
        "transaction": {"runtime": "COMMITTED", "configurationFile": "COMMITTED"},
        "path": str(destination),
        "modelChanged": previous_model is not None and previous_model != runtime.embedder.model_key,
        "config": config_value.model_dump(mode="json"),
    }
