"""Run-config persistence, re-run and edit prefill for the UI's background jobs.

A job launched from an operator form stores its normalized launch
configuration in the durable snapshot. A finished job can then be re-run
as-is (``POST /ui/jobs/{id}/rerun``) or taken back into its form pre-filled
(``?edit={id}``); the stored payload is re-validated at that boundary like
any other untrusted input.
"""

import re
from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from pydantic import ValidationError

from sa_app.api.app import create_app
from sa_app.api.job_configs import parse_job_config
from sa_app.api.jobs import JobManager
from sa_app.api.persistent_jobs import JobStore


def _register_tone_source(client: TestClient, tmp_path) -> str:
    """One folder source holding a single two-second tone under ``alice/``."""

    source_root = tmp_path / "rerun-recordings"
    speaker_root = source_root / "alice"
    speaker_root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate * 2, dtype=np.float32) / sample_rate
    tone = (0.25 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(speaker_root / "sample.wav", tone, sample_rate)
    added = client.post(
        "/v1/data-sources",
        json={"name": "Rerun recordings", "path": str(source_root), "sourceType": "folder"},
    )
    assert added.status_code == 200
    return str(added.json()["source"]["id"])


def test_parse_job_config_validates_the_stored_payload():
    analyze = parse_job_config(
        "analyze",
        {"sourceId": "s1", "relativePath": "a.wav", "operation": "process", "metric": "cosine"},
    )
    assert analyze.payload() == {"operation": "process", "metric": "cosine", "speakerId": None}

    enroll = parse_job_config(
        "enroll", {"sourceId": "s1", "selection": "selected", "speakerIds": ["alice"]}
    )
    assert enroll.payload() == {
        "selection": "selected",
        "speakerIds": ["alice"],
        "limit": 0,
        "fixedChannelIndex": None,
        "gsmMode": "roles",
    }

    benchmark = parse_job_config(
        "benchmark",
        {"datasetPath": "__builtin_smoke__", "options": {"scope": {"mode": "sample"}}},
    )
    assert benchmark.dataset_path == "__builtin_smoke__"

    # JSON-API launches persist their configuration on the API surface
    # (parse_api_job_config), but this UI parser rejects them at the boundary
    # — and a hand-edited row never gets past validation either.
    with pytest.raises(ValueError):
        parse_job_config("analysis", {"sourceId": "s1"})
    with pytest.raises(ValueError):
        parse_job_config("analyze", "not-a-mapping")
    with pytest.raises(ValidationError):
        parse_job_config(
            "analyze", {"sourceId": "s1", "relativePath": "a.wav", "operation": "bogus"}
        )
    with pytest.raises(ValidationError):
        parse_job_config("enroll", {"sourceId": "s1", "selection": "selected", "speakerIds": []})
    with pytest.raises(ValidationError):
        parse_job_config(
            "benchmark", {"datasetPath": "x", "options": {"scope": {"mode": "no-such-mode"}}}
        )


def test_set_config_persists_into_the_durable_snapshot(tmp_path):
    store = JobStore(tmp_path / "jobs.db")
    manager = JobManager(store)
    handle = manager.begin("analyze", 1, controllable=True)
    config = {"sourceId": "s1", "relativePath": "a.wav", "operation": "identify"}
    handle.set_config(config)
    assert handle.snapshot()["config"] == config
    manager.finish(handle.job_id)

    stored = store.get(handle.job_id)
    assert stored is not None
    assert stored["config"] == config


def test_analysis_submit_stores_run_config_and_reruns_it(demo_config, tmp_path):
    with TestClient(create_app(demo_config)) as client:
        source_id = _register_tone_source(client, tmp_path)
        analysis = client.post(
            "/ui/analyze",
            data={
                "source_id": source_id,
                "relative_path": "alice/sample.wav",
                "operation": "process",
                "metric": "cosine",
            },
            follow_redirects=False,
        )
        assert analysis.status_code == 303
        job_id = parse_qs(urlparse(analysis.headers["location"]).query)["job"][0]
        store = client.app.state.job_store
        stored = store.get(job_id)
        assert stored is not None
        assert stored["state"] == "completed"
        assert stored["config"] == {
            "sourceId": source_id,
            "relativePath": "alice/sample.wav",
            "operation": "process",
            "metric": "cosine",
        }

        page = client.get(f"/ui/jobs?job={job_id}")
        assert page.status_code == 200
        assert "Çalıştırma yapılandırması" in page.text
        assert f"/ui/jobs/{job_id}/rerun" in page.text
        assert f"/ui/analyze?edit={job_id}" in page.text

        rerun = client.post(f"/ui/jobs/{job_id}/rerun", follow_redirects=False)
        assert rerun.status_code == 303
        location = rerun.headers["location"]
        assert location.startswith("/ui/analyze?")
        redirected = parse_qs(urlparse(location).query)
        assert redirected["source"] == [source_id]
        assert redirected["operation"] == ["process"]
        new_id = redirected["job"][0]
        assert new_id != job_id
        relaunched = store.get(new_id)
        assert relaunched is not None
        assert relaunched["config"] == stored["config"]


def test_rerun_rejects_unfinished_missing_and_unconfigured_jobs(demo_config):
    with TestClient(create_app(demo_config)) as client:
        store = client.app.state.job_store
        store.save(
            "running-job",
            "-",
            "analyze",
            {"jobId": "running-job", "kind": "analyze", "state": "running"},
        )
        # A job from before run configs existed has nothing to re-run from.
        store.save(
            "legacy-job",
            "-",
            "analyze",
            {"jobId": "legacy-job", "kind": "analyze", "state": "completed"},
        )
        store.save(
            "analysis-job",
            "-",
            "analysis",
            {"jobId": "analysis-job", "kind": "analysis", "state": "completed"},
        )

        assert client.post("/ui/jobs/missing/rerun").status_code == 404
        assert client.post("/ui/jobs/running-job/rerun").status_code == 409
        assert client.post("/ui/jobs/legacy-job/rerun").status_code == 409
        assert client.post("/ui/jobs/analysis-job/rerun").status_code == 409

        # A running job shows no re-run affordance at all: its worker is live.
        page = client.get("/ui/jobs?job=running-job")
        assert page.status_code == 200
        assert "/rerun" not in page.text


def test_rerun_rejects_stale_sources_and_tampered_configs(demo_config):
    with TestClient(create_app(demo_config)) as client:
        store = client.app.state.job_store
        store.save(
            "stale-source",
            "-",
            "analyze",
            {
                "jobId": "stale-source",
                "kind": "analyze",
                "state": "completed",
                "config": {"sourceId": "gone", "relativePath": "a.wav", "operation": "process"},
            },
        )
        store.save(
            "tampered",
            "-",
            "analyze",
            {
                "jobId": "tampered",
                "kind": "analyze",
                "state": "failed",
                "config": {"sourceId": "x", "relativePath": "a.wav", "operation": "bogus"},
            },
        )

        assert client.post("/ui/jobs/stale-source/rerun").status_code == 409
        assert client.post("/ui/jobs/tampered/rerun").status_code == 422


def test_enroll_rerun_uses_the_stored_scope(demo_config, tmp_path):
    with TestClient(create_app(demo_config)) as client:
        source_id = _register_tone_source(client, tmp_path)
        enrollment = client.post(
            "/ui/enroll",
            data={"source_id": source_id, "selection": "selected", "speaker_ids": "alice"},
            follow_redirects=False,
        )
        assert enrollment.status_code == 303
        job_id = parse_qs(urlparse(enrollment.headers["location"]).query)["job"][0]
        store = client.app.state.job_store
        stored = store.get(job_id)
        assert stored is not None
        assert stored["config"]["selection"] == "selected"
        assert stored["config"]["speakerIds"] == ["alice"]

        rerun = client.post(f"/ui/jobs/{job_id}/rerun", follow_redirects=False)
        assert rerun.status_code == 303
        assert rerun.headers["location"].startswith("/ui/enroll?")
        new_id = parse_qs(urlparse(rerun.headers["location"]).query)["job"][0]
        relaunched = store.get(new_id)
        assert relaunched is not None
        assert relaunched["config"] == stored["config"]


def test_benchmark_rerun_launches_from_the_stored_configuration(demo_config):
    with TestClient(create_app(demo_config)) as client:
        store = client.app.state.job_store
        store.save(
            "bench-job",
            "-",
            "benchmark",
            {
                "jobId": "bench-job",
                "kind": "benchmark",
                "state": "failed",
                "config": {"datasetPath": "__builtin_smoke__", "options": {"metric": "cosine"}},
            },
        )

        rerun = client.post("/ui/jobs/bench-job/rerun", follow_redirects=False)
        assert rerun.status_code == 303
        assert rerun.headers["location"].startswith("/ui/admin/benchmarks?")
        new_id = parse_qs(urlparse(rerun.headers["location"]).query)["job"][0]
        relaunched = store.get(new_id)
        assert relaunched is not None
        assert relaunched["config"]["datasetPath"] == "__builtin_smoke__"
        assert relaunched["state"] == "completed"


def test_edit_prefill_renders_the_stored_analysis_configuration(demo_config, tmp_path):
    with TestClient(create_app(demo_config)) as client:
        source_id = _register_tone_source(client, tmp_path)
        analysis = client.post(
            "/ui/analyze",
            data={
                "source_id": source_id,
                "relative_path": "alice/sample.wav",
                "operation": "process",
                "metric": "hybrid",
            },
            follow_redirects=False,
        )
        job_id = parse_qs(urlparse(analysis.headers["location"]).query)["job"][0]

        page = client.get(f"/ui/analyze?edit={job_id}")
        assert page.status_code == 200
        assert re.search(r'<option value="alice/sample\.wav" selected', page.text)
        assert re.search(r'<option value="hybrid" selected', page.text)
        assert re.search(r'id="op-process"[^>]*checked', page.text)

        # The prefilled form names the job it is editing and offers the way
        # back to an empty form; a form without a resolved edit shows neither.
        banner = re.search(r'<div class="notice edit-context"[^>]*>.*?</div>', page.text, re.S)
        assert banner
        assert f'href="/ui/jobs?job={job_id}#job-panel"' in banner.group(0)
        assert 'href="/ui/analyze"' in banner.group(0)
        fresh = client.get(f"/ui/analyze?source={source_id}")
        assert "notice edit-context" not in fresh.text

        # An edit link that names another kind's job is ignored rather than
        # half-filling the form.
        client.app.state.job_store.save(
            "stray-job",
            "-",
            "enroll",
            {"jobId": "stray-job", "kind": "enroll", "state": "completed", "config": {}},
        )
        ignored = client.get("/ui/analyze?edit=stray-job")
        assert ignored.status_code == 200
        assert '<option value="hybrid" selected' not in ignored.text
        assert "notice edit-context" not in ignored.text


def test_edit_prefill_renders_the_stored_enrollment_scope(demo_config, tmp_path):
    with TestClient(create_app(demo_config)) as client:
        source_id = _register_tone_source(client, tmp_path)
        enrollment = client.post(
            "/ui/enroll",
            data={"source_id": source_id, "selection": "selected", "speaker_ids": "alice"},
            follow_redirects=False,
        )
        job_id = parse_qs(urlparse(enrollment.headers["location"]).query)["job"][0]

        page = client.get(f"/ui/enroll?edit={job_id}")
        assert page.status_code == 200
        assert 'value="selected" checked' in page.text
        assert re.search(r'name="speaker_ids" value="alice" checked', page.text)
        banner = re.search(r'<div class="notice edit-context"[^>]*>.*?</div>', page.text, re.S)
        assert banner
        assert f'href="/ui/jobs?job={job_id}#job-panel"' in banner.group(0)
        assert 'href="/ui/enroll"' in banner.group(0)


def test_edit_prefill_renders_the_stored_benchmark_options(demo_config):
    with TestClient(create_app(demo_config)) as client:
        client.app.state.job_store.save(
            "bench-edit",
            "-",
            "benchmark",
            {
                "jobId": "bench-edit",
                "kind": "benchmark",
                "state": "completed",
                "config": {
                    "datasetPath": "__builtin_smoke__",
                    "options": {
                        "metric": "l2",
                        "similarityThreshold": "0.42",
                        "scope": {"mode": "sample", "limitValue": "3"},
                    },
                },
            },
        )

        page = client.get("/ui/admin/benchmarks?edit=bench-edit")
        assert page.status_code == 200
        assert re.search(r'value="__builtin_smoke__" selected', page.text)
        assert 'value="0.42"' in page.text
        assert 'id="scope-sample" name="mode" value="sample" checked' in page.text
        assert re.search(r'name="limit_value"[^>]*value="3"', page.text)
        banner = re.search(r'<div class="notice edit-context"[^>]*>.*?</div>', page.text, re.S)
        assert banner
        assert 'href="/ui/jobs?job=bench-edit#job-panel"' in banner.group(0)
        assert 'href="/ui/admin/benchmarks"' in banner.group(0)
