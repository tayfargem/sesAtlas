"""API surface for concurrent jobs and gated catalog mutations.

Covers the multi-job endpoints added with the concurrent scheduling model
(``docs/plans/multi-job-scheduling.md``): the all-active listing, per-job
controls, the one-shot cap mapped to 429, and the catalog-mutation refusals
while a writer job runs.
"""

from __future__ import annotations

import asyncio

from config_factory import updated
from fastapi.testclient import TestClient
from starlette.requests import Request

from sa_app.api.app import create_app
from sa_app.api.catalog_gate import CatalogBusyError
from sa_app.api.jobs import JobLimitError


def _invoke(handler, exc):
    return asyncio.run(handler(Request({"type": "http", "method": "GET", "path": "/"}), exc))


def test_active_all_lists_every_running_job(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        manager = app.state.job_manager
        writer = manager.begin("benchmark", 1)
        shared = manager.begin("analysis", 1)

        payload = client.get("/v1/jobs/active/all").json()
        assert payload["active"] is True
        assert [job["jobId"] for job in payload["jobs"]] == [writer.job_id, shared.job_id]
        assert payload["jobs"][0]["jobClass"] == "writer"
        assert payload["jobs"][1]["jobClass"] == "shared"

        # The legacy endpoint still reports exactly one primary job.
        assert client.get("/v1/jobs/active").json()["jobId"] == writer.job_id

        manager.finish(shared.job_id)
        manager.finish(writer.job_id)
        assert client.get("/v1/jobs/active/all").json() == {"active": False, "jobs": []}


def test_per_job_controls_target_the_named_job(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        manager = app.state.job_manager
        handle = manager.begin("enroll", 20, controllable=True)

        paused = client.post(f"/v1/jobs/{handle.job_id}/pause")
        assert paused.status_code == 200, paused.text
        assert paused.json()["state"] == "paused"

        resumed = client.post(f"/v1/jobs/{handle.job_id}/resume")
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["state"] == "running"

        assert client.post("/v1/jobs/unknown-id/pause").status_code == 404

        stopped = client.post(f"/v1/jobs/{handle.job_id}/stop")
        assert stopped.status_code == 200, stopped.text
        assert stopped.json()["state"] == "cancelled"
        manager.finish(handle.job_id)


def test_job_limit_and_catalog_busy_error_mapping(demo_config):
    app = create_app(demo_config)

    limited = _invoke(app.exception_handlers[JobLimitError], JobLimitError("too many"))
    assert limited.status_code == 429
    assert limited.body == b'{"error":"TOO_MANY_JOBS","detail":"too many"}'

    benchmark_active = _invoke(
        app.exception_handlers[CatalogBusyError],
        CatalogBusyError("benchmark holds the catalog", code="BENCHMARK_ACTIVE"),
    )
    assert benchmark_active.status_code == 409
    assert b'"BENCHMARK_ACTIVE"' in benchmark_active.body

    catalog_busy = _invoke(
        app.exception_handlers[CatalogBusyError], CatalogBusyError("enroll holds the catalog")
    )
    assert catalog_busy.status_code == 409
    assert b'"CATALOG_BUSY"' in catalog_busy.body


def test_one_shot_cap_refuses_a_new_analysis_with_429(demo_config):
    config = demo_config.model_copy(deep=True)
    config = updated(config, api={"max_concurrent_jobs": 1})
    app = create_app(config)
    with TestClient(app) as client:
        manager = app.state.job_manager
        manager.begin("analysis", 1)

        response = client.post(
            "/v1/transcribe", files={"audio_file": ("a.wav", b"RIFF", "audio/wav")}
        )

        assert response.status_code == 429, response.text
        assert response.json()["error"] == "TOO_MANY_JOBS"
        manager.finish()


def test_merge_refused_while_benchmark_runs(demo_config):
    config = demo_config.model_copy(deep=True)
    config = updated(config, api={"catalog_maintenance_timeout_seconds": 0.2})
    app = create_app(config)
    with TestClient(app) as client:
        manager = app.state.job_manager
        # A controllable benchmark whose owning thread never parks at a
        # checkpoint, so the accepted-risk wait degrades to a refusal too.
        handle = manager.begin("benchmark", 1, controllable=True)

        refused = client.post("/v1/speakers/merge", json={"sourceId": "a", "targetId": "b"})
        assert refused.status_code == 409, refused.text
        assert refused.json()["error"] == "BENCHMARK_ACTIVE"
        assert "acceptBenchmarkRisk" in refused.json()["detail"]

        degraded = client.post(
            "/v1/speakers/merge",
            json={"sourceId": "a", "targetId": "b", "acceptBenchmarkRisk": True},
        )
        assert degraded.status_code == 409, degraded.text
        assert degraded.json()["error"] == "CATALOG_BUSY"

        # The gate's cleanup resumed the benchmark; the writer slot is intact.
        assert client.get("/v1/jobs/active").json()["state"] == "running"
        manager.finish(handle.job_id)
