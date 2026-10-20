"""System routes: health, version, readiness, configuration and benchmarks.

Reads runtime state from ``app.state`` rather than closing over the
composition root, matching the other routers under ``sa_app/api/routers/``.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from sa_app import __version__
from sa_app.api.benchmark_runs import (
    execute_benchmark,
    list_benchmark_datasets,
    resolve_benchmark_manifest,
    run_builtin_smoke_benchmark,
)
from sa_app.api.job_configs import ApiBenchmarkConfig
from sa_app.api.runtime import current_services
from sa_app.benchmark import (
    delete_benchmark_run,
    list_benchmark_runs,
    load_benchmark_run,
    restore_benchmark_run,
)
from sa_app.config import ApplicationConfig, save_local_config
from sa_app.orchestration.services import ApplicationServices
from sa_app.resources import (
    detect_cpu_budget,
    detect_memory_budget_mb,
    detect_thread_budget,
)
from sa_app.versions import ALGORITHM_VERSIONS
from sa_core.utils.device import resolve_device
from sa_speaker.embedding.registry import known_embedding_models

logger = logging.getLogger("sa_app.api.routers.system")

router = APIRouter()


def validated_config(payload: dict[str, Any]) -> ApplicationConfig:
    try:
        return ApplicationConfig.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=exc.errors(include_url=False, include_context=False),
        ) from exc


def validated_runtime_config(payload: dict[str, Any]) -> ApplicationConfig:
    return validated_config(payload)


@router.get("/health")
def health(request: Request):
    data_sources = request.app.state.data_sources
    payload: dict[str, Any] = {"status": "alive"}
    if data_sources.warning:
        payload["warnings"] = [{"component": "dataSources", "detail": data_sources.warning}]
    return payload


@router.get("/v1/version")
def version_information(request: Request):
    state = request.app.state.service_state
    runtime = current_services(state)
    current = state.config

    def resolved(preference: str) -> str:
        try:
            return str(resolve_device(preference))  # type: ignore[arg-type]
        except Exception:
            return "unavailable"

    def component_device(component: Any, preference: str) -> str:
        device = getattr(component, "device", None)
        return str(device) if device else resolved(preference)

    def optional_device(enabled: bool, component: Any, preference: str) -> str:
        if not enabled or component is None:
            return "disabled"
        return component_device(component, preference)

    return {
        "application": __version__,
        "algorithms": ALGORITHM_VERSIONS,
        "runtime": {
            "embedding": runtime.embedder.model_key,
            "search": f"{current.search.backend}:{current.search.metric}",
            "vad": current.vad.provider if current.vad.enabled else "disabled",
            "diarization": (
                current.diarization.provider if current.diarization.enabled else "disabled"
            ),
            "emotion": (runtime.emotion.model_key if runtime.emotion is not None else "disabled"),
            "transcription": (
                current.stt.model if runtime.transcription is not None else "disabled"
            ),
        },
        "resources": {
            "cpuBudget": detect_cpu_budget(),
            "memoryBudgetMb": detect_memory_budget_mb(),
            "threadBudget": (
                current.api.thread_budget
                if current.api.thread_budget is not None
                else detect_thread_budget()
            ),
        },
        "devices": {
            "app": resolved(current.app.device),
            "embedding": component_device(runtime.embedder, current.embedding.device),
            "vad": (f"{current.vad.provider} (cpu)" if current.vad.enabled else "disabled"),
            "diarization": (
                current.diarization.provider if current.diarization.enabled else "disabled"
            ),
            "emotion": optional_device(
                current.emotion.enabled, runtime.emotion, current.emotion.device
            ),
            "transcription": optional_device(
                current.stt.enabled,
                getattr(runtime.transcription, "engine", None),
                current.stt.device,
            ),
        },
    }


@router.get("/ready")
def ready(request: Request):
    state = request.app.state.service_state
    try:
        runtime: ApplicationServices = current_services(state)
        runtime.repository.db.connection.execute("SELECT 1").fetchone()
        current = state.config
        if current.vad.enabled:
            runtime.pipeline.vad.warm_up()
        if current.diarization.enabled:
            runtime.pipeline.diarizer.warm_up()
        if runtime.emotion is not None:
            runtime.emotion.analyzer.warm_up()
        return {
            "status": "ready",
            "components": {
                "database": "ready",
                "embedding": runtime.embedder.model_key,
                "device": getattr(runtime.embedder, "device", "cpu"),
                "search": current.search.backend,
                "emotion": (
                    runtime.emotion.model_key if runtime.emotion is not None else "disabled"
                ),
                "stt": current.stt.model if runtime.transcription is not None else "disabled",
            },
        }
    except Exception:
        # /ready is auth-exempt: raw exception text (paths, driver details)
        # stays in the server log, not in an unauthenticated response body.
        logger.exception("readiness check failed")
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "detail": "A component failed its readiness check; see the server log",
            },
        )


@router.get("/v1/config")
def get_configuration(request: Request):
    state = request.app.state.service_state
    return {
        "status": "ACTIVE",
        "config": state.config.model_dump(mode="json"),
    }


@router.post("/v1/config/validate")
def validate_configuration(payload: Annotated[dict[str, Any], Body()]):
    config_value = validated_config(payload)
    return {
        "status": "VALID",
        "config": config_value.model_dump(mode="json"),
    }


@router.post("/v1/config/apply")
def apply_configuration(request: Request, payload: Annotated[dict[str, Any], Body()]):
    state = request.app.state.service_state
    config_value = validated_runtime_config(payload)
    previous_model = state.services.embedder.model_key if state.services is not None else None
    runtime = state.apply(config_value)
    request.app.state.job_manager.set_limits(
        max_shared_jobs=config_value.api.max_concurrent_jobs,
        max_writer_jobs=config_value.api.max_writer_jobs,
    )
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


@router.post("/v1/config/save")
def save_configuration(request: Request, payload: Annotated[dict[str, Any], Body()]):
    state = request.app.state.service_state
    config_value = validated_runtime_config(payload)
    previous_model = state.services.embedder.model_key if state.services is not None else None
    runtime = state.apply(config_value)
    request.app.state.job_manager.set_limits(
        max_shared_jobs=config_value.api.max_concurrent_jobs,
        max_writer_jobs=config_value.api.max_writer_jobs,
    )
    try:
        path = save_local_config(config_value)
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "message": str(exc),
                "transaction": {
                    "runtime": "COMMITTED",
                    "configurationFile": "FAILED",
                },
            },
        ) from exc
    return {
        "status": "SAVED_AND_APPLIED",
        "transaction": {"runtime": "COMMITTED", "configurationFile": "COMMITTED"},
        "path": str(path),
        "modelChanged": previous_model is not None and previous_model != runtime.embedder.model_key,
        "config": config_value.model_dump(mode="json"),
    }


@router.get("/v1/embedding-models")
def embedding_models():
    return {"models": known_embedding_models()}


@router.get("/v1/benchmarks")
def benchmark_history(request: Request, limit: Annotated[int, Query(ge=1, le=500)] = 100):
    state = request.app.state.service_state
    return {
        "runs": list_benchmark_runs(state.config.benchmark.history_directory, limit),
        "historyDirectory": str(state.config.benchmark.history_directory),
    }


@router.get("/v1/benchmarks/{run_id}")
def benchmark_run_detail(request: Request, run_id: str):
    state = request.app.state.service_state
    record = load_benchmark_run(state.config.benchmark.history_directory, run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Benchmark run was not found")
    return record


@router.delete("/v1/benchmarks/{run_id}", status_code=204)
def delete_run_history(request: Request, run_id: str):
    state = request.app.state.service_state
    deleted = delete_benchmark_run(state.config.benchmark.history_directory, run_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Benchmark run was not found")
    return None


@router.post("/v1/benchmarks/{run_id}/undelete", status_code=204)
def undelete_run_history(request: Request, run_id: str):
    state = request.app.state.service_state
    restored = restore_benchmark_run(state.config.benchmark.history_directory, run_id)
    if not restored:
        raise HTTPException(status_code=404, detail="Deleted benchmark run was not found")
    return None


@router.get("/v1/benchmark-datasets")
def benchmark_datasets(request: Request):
    data_sources = request.app.state.data_sources
    return list_benchmark_datasets(data_sources)


@router.post("/v1/benchmarks/run")
def run_dashboard_benchmark(request: Request, payload: Annotated[dict[str, Any], Body()]):
    state = request.app.state.service_state
    data_sources = request.app.state.data_sources
    job_manager = request.app.state.job_manager
    dataset_path = str(payload.get("datasetPath", ""))
    options = payload.get("configuration") or {}
    # Stored as sent (no validation here), so the original request's error
    # path stays untouched; the re-run endpoint re-validates before replay.
    job_config = ApiBenchmarkConfig.model_construct(
        dataset_path=dataset_path, configuration=options
    ).stored()
    if dataset_path == "__builtin_smoke__":
        return {
            "status": "COMPLETED",
            "report": run_builtin_smoke_benchmark(
                state.config, job_manager, options, job_config=job_config
            ),
        }
    try:
        manifest, generated_manifest, warnings = resolve_benchmark_manifest(
            state.config, data_sources, dataset_path, scope=options.get("scope")
        )
    except (KeyError, OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        if not manifest.is_file() or manifest.suffix.lower() != ".csv":
            raise HTTPException(status_code=422, detail="A readable CSV datasetPath is required")
        try:
            report = execute_benchmark(
                state.config, job_manager, manifest, options, job_config=job_config
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        if generated_manifest is not None:
            generated_manifest.unlink(missing_ok=True)
    response = {"status": "COMPLETED", "report": report}
    if warnings:
        response["scientificValidity"] = "SMOKE_ONLY"
        response["warnings"] = warnings
    return response
