"""Re-running stored JSON-API launches, shared by both operator surfaces.

A finished JSON API job stores the request values it launched with (see
``sa_app.api.job_configs``). This module validates such a stored launch
against every boundary the original request faced and queues the replay as a
fresh job whose outcome arrives through its durable result. It is shared by
the REST endpoint ``POST /v1/jobs/{jobId}/rerun`` and the operator UI's job
cards, so a launch replays identically no matter which surface asked; each
caller owns its own job lookup and error presentation. It deliberately
contains no FastAPI route definitions.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, HTTPException

from sa_app.api.analysis import (
    batch_worker_operation,
    resolve_batch_entries,
    validate_json_batch,
)
from sa_app.api.benchmark_runs import (
    begin_benchmark_job,
    execute_benchmark,
    resolve_benchmark_manifest,
    run_builtin_smoke_benchmark,
)
from sa_app.api.helpers import ensure_allowed_data_path
from sa_app.api.inference_executor import InferenceRequest
from sa_app.api.job_configs import (
    ApiAnalysisBatchConfig,
    ApiBenchmarkConfig,
    ApiDataSourceEnrollConfig,
    ApiGsmEnrollConfig,
    ApiJobConfig,
    ApiProcessFileConfig,
)
from sa_app.api.jobs import JobHandle, JobManager
from sa_app.api.runtime import execute_request
from sa_app.api.serializers import serialize
from sa_app.api.workflows import (
    analyze_data_source_file,
    begin_analysis_batch,
    run_analysis_batch,
    run_gsm_enroll,
)


def _run_api_analysis_batch(
    app: Any,
    entries: list[tuple[str, Path]],
    operation: str,
    speaker_id: str | None,
    metric: str | None,
    audio_url_prefix: str | None,
    handle: JobHandle,
) -> None:
    """Run a replayed JSON batch after the response and persist its result."""

    handle.claim_ownership()
    state = app.state.service_state
    manager = app.state.job_manager
    try:
        # Background tasks have no request contextvar, so the run's lease is
        # held explicitly; execute_request resolves its own services under it.
        with state.lease():
            result = run_analysis_batch(
                state,
                handle,
                entries,
                operation,
                speaker_id=speaker_id,
                metric=metric,
                audio_url_prefix=audio_url_prefix,
            )
        handle.set_result(result)
    except Exception as exc:
        handle.fail(str(exc))
    finally:
        manager.finish(handle.job_id)


def _run_api_process_file(app: Any, config: ApiProcessFileConfig, handle: JobHandle) -> None:
    """Run one replayed source-file operation after the response."""

    handle.claim_ownership()
    state = app.state.service_state
    manager = app.state.job_manager
    try:
        with state.lease() as runtime:
            result = analyze_data_source_file(
                runtime,
                app.state.data_sources,
                state.config,
                config.source_id,
                config.relative_path,
                operation=config.operation,
                metric=config.metric,
                speaker_id=config.speaker_id,
                handle=handle,
            )
        handle.set_result(serialize(result))
    except Exception as exc:
        handle.fail(str(exc))
    finally:
        manager.finish(handle.job_id)


def _run_api_gsm_enroll(app: Any, payload: dict[str, Any], handle: JobHandle) -> None:
    """Run one replayed GSM-folder enrollment after the response."""

    handle.claim_ownership()
    state = app.state.service_state
    manager = app.state.job_manager
    try:
        with state.lease() as runtime:
            result = run_gsm_enroll(state.config, runtime, payload, handle)
        handle.set_result(serialize(result))
    except Exception as exc:
        handle.fail(str(exc))
    finally:
        manager.finish(handle.job_id)


def _run_api_ds_enroll(
    app: Any, source_id: str, payload: dict[str, Any], handle: JobHandle
) -> None:
    """Run one replayed source enrollment after the response."""

    handle.claim_ownership()
    state = app.state.service_state
    manager = app.state.job_manager
    try:
        with state.lease():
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
        handle.set_result(serialize(result))
    except Exception as exc:
        handle.fail(str(exc))
    finally:
        manager.finish(handle.job_id)


def _run_api_benchmark(
    app: Any,
    config: ApiBenchmarkConfig,
    manifest: Path | None,
    generated_manifest: Path | None,
    warnings: list[str],
    handle: JobHandle,
) -> None:
    """Run one replayed benchmark after the response and persist its result."""

    handle.claim_ownership()
    state = app.state.service_state
    manager = app.state.job_manager
    try:
        if manifest is None:
            report = run_builtin_smoke_benchmark(
                state.config, manager, config.configuration, handle=handle
            )
        else:
            try:
                report = execute_benchmark(
                    state.config, manager, manifest, config.configuration, handle=handle
                )
            finally:
                if generated_manifest is not None:
                    generated_manifest.unlink(missing_ok=True)
        response: dict[str, Any] = {"status": "COMPLETED", "report": report}
        if warnings:
            response["scientificValidity"] = "SMOKE_ONLY"
            response["warnings"] = warnings
        handle.set_result(serialize(response))
    except Exception as exc:
        handle.fail(str(exc))
    finally:
        manager.finish(handle.job_id)


def prepare_api_rerun(
    config: ApiJobConfig, *, app: Any, background_tasks: BackgroundTasks
) -> JobHandle:
    """Validate a stored API launch, begin a fresh job and queue its replay.

    The stored payload is untrusted input, so every boundary check the
    original request performed — payload validation, source existence, entry
    resolution, the path allowlist, benchmark dataset resolution — runs here,
    synchronously, before a fresh job is queued. Only the run itself moves to
    the background, where it reports its outcome through the new job's
    durable result. Raises ``HTTPException`` (409 for a stale source, 422
    for values that can no longer run) without a job to stream, which both
    surfaces already map the same way.
    """
    state = app.state.service_state
    data_sources = app.state.data_sources
    job_manager: JobManager = app.state.job_manager
    if not config.replayable:
        raise HTTPException(
            status_code=422,
            detail="This job consumed its uploaded files with its request and cannot be re-run",
        )

    if isinstance(config, ApiAnalysisBatchConfig):
        operation, metric, speaker_id, all_metrics, source = validate_json_batch(config.payload)
        # The model already re-validated the payload; this call extracts the
        # values. A source deleted since the original run is the same
        # conflict the UI's re-run answers with, not the original endpoint's
        # 404: the run context, not the request, is what changed.
        source_id = str(source.get("id", "")).strip()
        if source_id:
            try:
                data_sources.get(source_id)
            except KeyError:
                raise HTTPException(
                    status_code=409,
                    detail="The source this job ran on is no longer available",
                ) from None
        entries = resolve_batch_entries(
            source,
            config.payload["paths"],
            data_sources=data_sources,
            ensure_allowed_data_path=lambda raw: ensure_allowed_data_path(
                raw, state.config.api.allowed_data_roots
            ),
            store_root=state.config.paths.enrollment.resolve(),
        )
        handle = begin_analysis_batch(job_manager, entries)
        handle.set_config(config.stored())
        audio_url_prefix = None
        if str(source.get("type", "")) == "data-source" and source_id:
            audio_url_prefix = f"/v1/data-sources/{source_id}/audio?path="
        background_tasks.add_task(
            _run_api_analysis_batch,
            app,
            entries,
            batch_worker_operation(operation, all_metrics),
            speaker_id,
            metric,
            audio_url_prefix,
            handle,
        )
        return handle

    if isinstance(config, ApiProcessFileConfig):
        try:
            source = data_sources.get(config.source_id)
        except KeyError:
            raise HTTPException(
                status_code=409,
                detail="The source this job ran on is no longer available",
            ) from None
        try:
            ensure_allowed_data_path(str(source["path"]), state.config.api.allowed_data_roots)
            data_sources.resolve_audio(config.source_id, config.relative_path)
        except (KeyError, OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        # Mirrors the process endpoint's begin so both runs look alike.
        handle = job_manager.begin(
            "analysis",
            1,
            "Ses analizi çalışıyor…",
            phase="analyze",
            controllable=True,
            job_class="shared",
        )
        handle.set_config(config.stored())
        background_tasks.add_task(_run_api_process_file, app, config, handle)
        return handle

    if isinstance(config, ApiGsmEnrollConfig):
        try:
            ensure_allowed_data_path(config.directory, state.config.api.allowed_data_roots)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        # Mirrors the gsm-enroll endpoint's begin.
        handle = job_manager.begin(
            "enroll",
            0,
            "GSM klasörü taranıyor…",
            phase="enroll",
            controllable=True,
            job_class="writer",
        )
        handle.set_config(config.stored())
        background_tasks.add_task(_run_api_gsm_enroll, app, config.payload(), handle)
        return handle

    if isinstance(config, ApiDataSourceEnrollConfig):
        try:
            source = data_sources.get(config.source_id)
        except KeyError:
            raise HTTPException(
                status_code=409,
                detail="The source this job ran on is no longer available",
            ) from None
        try:
            ensure_allowed_data_path(str(source["path"]), state.config.api.allowed_data_roots)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        # Mirrors the source-enroll endpoint's begin.
        handle = job_manager.begin(
            "enroll",
            0,
            "Envanter taranıyor…",
            phase="enroll",
            controllable=True,
            job_class="writer",
        )
        handle.set_config(config.stored())
        background_tasks.add_task(_run_api_ds_enroll, app, config.source_id, config.payload, handle)
        return handle

    # The remaining shape is a benchmark run: every other kind returned above
    # and the unreplayable upload configs were refused before the branches.
    assert isinstance(config, ApiBenchmarkConfig)
    builtin_smoke = config.dataset_path == "__builtin_smoke__"
    manifest: Path | None = None
    generated_manifest: Path | None = None
    warnings: list[str] = []
    if not builtin_smoke:
        try:
            manifest, generated_manifest, warnings = resolve_benchmark_manifest(
                state.config,
                data_sources,
                config.dataset_path,
                scope=config.configuration.get("scope"),
            )
        except (KeyError, OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not manifest.is_file() or manifest.suffix.lower() != ".csv":
            if generated_manifest is not None:
                generated_manifest.unlink(missing_ok=True)
            raise HTTPException(status_code=422, detail="A readable CSV datasetPath is required")
    try:
        handle = begin_benchmark_job(job_manager, builtin_smoke=builtin_smoke)
        handle.set_config(config.stored())
        background_tasks.add_task(
            _run_api_benchmark,
            app,
            config,
            manifest,
            generated_manifest,
            warnings,
            handle,
        )
    except Exception:
        # A busy/limit refusal never queues the task, so the generated
        # manifest would leak without this boundary.
        if generated_manifest is not None:
            generated_manifest.unlink(missing_ok=True)
        raise
    return handle
