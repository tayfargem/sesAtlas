"""JSON-API re-runs from the stored launch configuration.

Every ``/v1/*`` endpoint that begins a durable job stores the request values
it launched with, marked ``via: "api"`` so the operator UI can tell them
apart from form launches. ``POST /v1/jobs/{jobId}/rerun`` replays a finished
job through the same boundary checks as the original request — validation,
source resolution and the path allowlist run synchronously before a fresh
job is queued — and the replayed run persists its outcome as the new job's
durable result, so a re-run is observable exactly like the original response.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote_plus

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_job_rerun import _register_tone_source

from sa_app.api.app import create_app
from sa_app.api.job_configs import (
    ApiAnalysisBatchConfig,
    ApiProcessFileConfig,
    parse_api_job_config,
    parse_job_config,
)


def _job_of_kind(client: TestClient, kind: str) -> dict[str, Any]:
    """The newest stored job of this kind (the store lists newest first)."""
    jobs = client.get("/v1/jobs").json()["jobs"]
    return next(job for job in jobs if job["kind"] == kind)


def test_parse_api_job_config_dispatches_and_rejects_foreign_configs():
    batch = parse_api_job_config(
        "analysis",
        {
            "via": "api",
            "endpoint": "analysis-batch",
            "payload": {
                "operation": "process",
                "metric": "cosine",
                "paths": ["a.wav"],
                "source": {"type": "library"},
            },
        },
    )
    assert isinstance(batch, ApiAnalysisBatchConfig)

    process = parse_api_job_config(
        "analysis",
        {
            "via": "api",
            "endpoint": "data-source-process",
            "sourceId": "s1",
            "relativePath": "a.wav",
            "operation": "identify",
        },
    )
    assert isinstance(process, ApiProcessFileConfig)
    assert process.payload() == {"operation": "identify", "metric": None, "speakerId": None}

    # Each surface only re-runs what it launched: UI form configs stop at the
    # API boundary (and vice versa), and so do unknown or mismatched rows.
    with pytest.raises(ValueError):
        parse_api_job_config("enroll", {"sourceId": "s1"})
    with pytest.raises(ValueError):
        parse_job_config("enroll", {"via": "api", "endpoint": "gsm-enroll", "directory": "/x"})
    with pytest.raises(ValueError):
        parse_api_job_config("analyze", {"via": "api", "endpoint": "analysis-batch", "payload": {}})
    with pytest.raises(ValueError):
        parse_api_job_config("enroll", {"via": "api", "endpoint": "analysis-batch", "payload": {}})
    with pytest.raises(ValueError):
        parse_api_job_config("analysis", {"via": "api", "endpoint": "no-such-endpoint"})
    with pytest.raises(ValueError):
        parse_api_job_config("analysis", None)
    with pytest.raises(ValueError):
        parse_api_job_config("analysis", "not-a-mapping")

    # Malformed stored values are rejected as invalid configuration (422 at
    # the endpoint), not mistaken for a run.
    with pytest.raises(ValidationError):
        parse_api_job_config(
            "analysis",
            {"via": "api", "endpoint": "analysis-batch", "payload": {"operation": "bogus"}},
        )
    with pytest.raises(ValidationError):
        parse_api_job_config(
            "analysis",
            {"via": "api", "endpoint": "data-source-process", "relativePath": "a.wav"},
        )
    with pytest.raises(ValidationError):
        parse_api_job_config(
            "benchmark",
            {
                "via": "api",
                "endpoint": "benchmark-run",
                "datasetPath": "d.csv",
                "configuration": {"scope": {"mode": "no-such-mode"}},
            },
        )


def test_json_batch_stores_config_and_reruns_it(demo_config, tmp_path):
    with TestClient(create_app(demo_config)) as client:
        source_id = _register_tone_source(client, tmp_path)
        response = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "process",
                "metric": "cosine",
                "source": {"type": "data-source", "id": source_id},
                "paths": ["alice/sample.wav"],
            },
        )
        assert response.status_code == 200
        store = client.app.state.job_store
        original = _job_of_kind(client, "analysis")
        stored = store.get(original["jobId"])
        assert stored is not None
        assert stored["config"]["via"] == "api"
        assert stored["config"]["endpoint"] == "analysis-batch"
        assert stored["config"]["payload"]["paths"] == ["alice/sample.wav"]
        # The UI re-runs API launches cross-surface too, landing on the job
        # history because a batch has no source page of its own.
        ui_rerun = client.post(f"/ui/jobs/{original['jobId']}/rerun", follow_redirects=False)
        assert ui_rerun.status_code == 303
        assert ui_rerun.headers["location"].startswith("/ui/jobs?job=")

        rerun = client.post(f"/v1/jobs/{original['jobId']}/rerun")
        assert rerun.status_code == 202
        replayed = rerun.json()
        assert replayed["jobId"] != original["jobId"]
        assert replayed["config"] == stored["config"]

        relaunched = store.get(replayed["jobId"])
        assert relaunched is not None
        assert relaunched["state"] == "completed"
        assert relaunched["result"]["total"] == 1
        assert relaunched["result"]["completed"] == 1
        # A re-run of the re-run stores the same canonical configuration.
        chained = client.post(f"/v1/jobs/{replayed['jobId']}/rerun")
        assert chained.status_code == 202
        assert chained.json()["config"] == stored["config"]


def test_data_source_process_stores_config_and_reruns_it(demo_config, tmp_path):
    with TestClient(create_app(demo_config)) as client:
        source_id = _register_tone_source(client, tmp_path)
        response = client.post(
            f"/v1/data-sources/{source_id}/process",
            json={
                "relativePath": "alice/sample.wav",
                "operation": "process",
                "metric": "cosine",
            },
        )
        assert response.status_code == 200
        store = client.app.state.job_store
        original = _job_of_kind(client, "analysis")
        stored = store.get(original["jobId"])
        assert stored is not None
        assert stored["config"] == {
            "via": "api",
            "endpoint": "data-source-process",
            "sourceId": source_id,
            "relativePath": "alice/sample.wav",
            "operation": "process",
            "metric": "cosine",
        }

        rerun = client.post(f"/v1/jobs/{original['jobId']}/rerun")
        assert rerun.status_code == 202
        relaunched = store.get(rerun.json()["jobId"])
        assert relaunched is not None
        assert relaunched["state"] == "completed"
        assert relaunched["config"] == stored["config"]
        assert relaunched["result"]


def test_data_source_enroll_stores_config_and_reruns_it(demo_config, tmp_path):
    with TestClient(create_app(demo_config)) as client:
        source_id = _register_tone_source(client, tmp_path)
        response = client.post(
            f"/v1/data-sources/{source_id}/enroll",
            json={"selection": "selected", "speakerIds": ["alice"]},
        )
        assert response.status_code == 200
        store = client.app.state.job_store
        original = _job_of_kind(client, "enroll")
        stored = store.get(original["jobId"])
        assert stored is not None
        assert stored["config"] == {
            "via": "api",
            "endpoint": "data-source-enroll",
            "sourceId": source_id,
            "payload": {"selection": "selected", "speakerIds": ["alice"]},
        }

        rerun = client.post(f"/v1/jobs/{original['jobId']}/rerun")
        assert rerun.status_code == 202
        relaunched = store.get(rerun.json()["jobId"])
        assert relaunched is not None
        assert relaunched["state"] == "completed"
        assert relaunched["config"] == stored["config"]
        assert relaunched["result"]


def test_benchmark_smoke_stores_config_and_reruns_it(demo_config):
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/v1/benchmarks/run",
            json={"datasetPath": "__builtin_smoke__", "configuration": {"metric": "cosine"}},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "COMPLETED"
        store = client.app.state.job_store
        original = _job_of_kind(client, "benchmark")
        stored = store.get(original["jobId"])
        assert stored is not None
        assert stored["config"] == {
            "via": "api",
            "endpoint": "benchmark-run",
            "datasetPath": "__builtin_smoke__",
            "configuration": {"metric": "cosine"},
        }
        # The UI re-runs the API launch too — same kind, same screen.
        ui_rerun = client.post(f"/ui/jobs/{original['jobId']}/rerun", follow_redirects=False)
        assert ui_rerun.status_code == 303
        assert ui_rerun.headers["location"].startswith("/ui/admin/benchmarks?job=")

        rerun = client.post(f"/v1/jobs/{original['jobId']}/rerun")
        assert rerun.status_code == 202
        relaunched = store.get(rerun.json()["jobId"])
        assert relaunched is not None
        assert relaunched["state"] == "completed"
        assert relaunched["config"] == stored["config"]
        assert relaunched["result"]["status"] == "COMPLETED"
        assert relaunched["result"]["report"]


def test_source_dataset_benchmark_reruns_through_manifest_resolution(demo_config, tmp_path):
    """A re-run re-resolves its dataset, including the generated manifest."""
    with TestClient(create_app(demo_config)) as client:
        source_id = _register_tone_source(client, tmp_path)
        response = client.post(
            "/v1/benchmarks/run",
            json={"datasetPath": f"__source__:{source_id}", "configuration": {}},
        )
        assert response.status_code == 200, response.text
        assert response.json()["warnings"]
        store = client.app.state.job_store
        original = _job_of_kind(client, "benchmark")
        stored = store.get(original["jobId"])
        assert stored is not None
        assert stored["config"] == {
            "via": "api",
            "endpoint": "benchmark-run",
            "datasetPath": f"__source__:{source_id}",
            "configuration": {},
        }

        rerun = client.post(f"/v1/jobs/{original['jobId']}/rerun")
        assert rerun.status_code == 202, rerun.text
        relaunched = store.get(rerun.json()["jobId"])
        assert relaunched is not None
        assert relaunched["state"] == "completed", relaunched.get("error")
        assert relaunched["config"] == stored["config"]
        assert relaunched["result"]["report"]
        assert relaunched["result"]["warnings"]


def test_gsm_enroll_stores_config_and_reruns_it(demo_config, tmp_path, tone_factory):
    gsm_root = tmp_path / "gsm"
    phone = gsm_root / "90555001122"
    phone.mkdir(parents=True)
    # The default GSM mode enrolls the customer channel of stereo recordings
    # whose filename carries a direction term.
    tone_factory("gsm/90555001122/2026-01-01_10-00-00_gelen_1.wav", 190.0, stereo=True)
    with TestClient(create_app(demo_config)) as client:
        response = client.post("/v1/enrollment/gsm-enroll", json={"directory": str(gsm_root)})
        assert response.status_code == 200
        store = client.app.state.job_store
        original = _job_of_kind(client, "enroll")
        stored = store.get(original["jobId"])
        assert stored is not None
        assert stored["config"] == {
            "via": "api",
            "endpoint": "gsm-enroll",
            "directory": str(gsm_root),
            "split": False,
            "phoneNumbers": [],
        }

        rerun = client.post(f"/v1/jobs/{original['jobId']}/rerun")
        assert rerun.status_code == 202
        relaunched = store.get(rerun.json()["jobId"])
        assert relaunched is not None
        assert relaunched["state"] == "completed"
        assert relaunched["config"] == stored["config"]
        assert relaunched["result"]


def test_gsm_enroll_rerun_refuses_directories_outside_the_roots(demo_config, tmp_path):
    outside = tmp_path.parent / "outside-allowed-roots"
    with TestClient(create_app(demo_config)) as client:
        response = client.post("/v1/enrollment/gsm-enroll", json={"directory": str(outside)})
        assert response.status_code == 422
        original = _job_of_kind(client, "enroll")
        assert original["state"] == "failed"
        assert original["config"] == {
            "via": "api",
            "endpoint": "gsm-enroll",
            "directory": str(outside),
            "split": False,
            "phoneNumbers": [],
        }

        # The path allowlist runs again before anything is queued, so the
        # refused directory is refused at re-run time with no fresh job.
        before = len(client.get("/v1/jobs").json()["jobs"])
        rerun = client.post(f"/v1/jobs/{original['jobId']}/rerun")
        assert rerun.status_code == 422
        assert client.get("/v1/jobs/active").json() == {"active": False}
        assert len(client.get("/v1/jobs").json()["jobs"]) == before


def test_rerun_maps_missing_unfinished_wrong_kind_and_origin(demo_config):
    with TestClient(create_app(demo_config)) as client:
        store = client.app.state.job_store
        store.save(
            "running",
            "-",
            "analysis",
            {"jobId": "running", "kind": "analysis", "state": "running"},
        )
        # A one-shot inference job never stores a configuration.
        store.save(
            "one-shot",
            "-",
            "analysis",
            {"jobId": "one-shot", "kind": "analysis", "state": "completed"},
        )
        store.save(
            "ui-analyze",
            "-",
            "analyze",
            {
                "jobId": "ui-analyze",
                "kind": "analyze",
                "state": "completed",
                "config": {"sourceId": "s1", "relativePath": "a.wav", "operation": "process"},
            },
        )
        store.save(
            "ui-enroll",
            "-",
            "enroll",
            {
                "jobId": "ui-enroll",
                "kind": "enroll",
                "state": "completed",
                "config": {"sourceId": "s1"},
            },
        )
        store.save(
            "tampered",
            "-",
            "analysis",
            {
                "jobId": "tampered",
                "kind": "analysis",
                "state": "completed",
                "config": {
                    "via": "api",
                    "endpoint": "analysis-batch",
                    "payload": {"operation": "bogus"},
                },
            },
        )

        assert client.post("/v1/jobs/missing/rerun").status_code == 404
        assert client.post("/v1/jobs/running/rerun").status_code == 409
        one_shot = client.post("/v1/jobs/one-shot/rerun")
        assert one_shot.status_code == 409
        assert "no re-runnable configuration" in one_shot.json()["detail"]
        assert client.post("/v1/jobs/ui-analyze/rerun").status_code == 409
        ui_enroll = client.post("/v1/jobs/ui-enroll/rerun")
        assert ui_enroll.status_code == 409
        assert "operator UI" in ui_enroll.json()["detail"]
        assert client.post("/v1/jobs/tampered/rerun").status_code == 422


def test_rerun_refuses_stale_sources_before_queueing(demo_config, tmp_path):
    with TestClient(create_app(demo_config)) as client:
        store = client.app.state.job_store
        store.save(
            "gone-process",
            "-",
            "analysis",
            {
                "jobId": "gone-process",
                "kind": "analysis",
                "state": "completed",
                "config": {
                    "via": "api",
                    "endpoint": "data-source-process",
                    "sourceId": "gone",
                    "relativePath": "a.wav",
                    "operation": "identify",
                },
            },
        )
        store.save(
            "gone-batch",
            "-",
            "analysis",
            {
                "jobId": "gone-batch",
                "kind": "analysis",
                "state": "completed",
                "config": {
                    "via": "api",
                    "endpoint": "analysis-batch",
                    "payload": {
                        "operation": "identify",
                        "source": {"type": "data-source", "id": "gone"},
                        "paths": ["a.wav"],
                    },
                },
            },
        )
        store.save(
            "gone-enroll",
            "-",
            "enroll",
            {
                "jobId": "gone-enroll",
                "kind": "enroll",
                "state": "completed",
                "config": {
                    "via": "api",
                    "endpoint": "data-source-enroll",
                    "sourceId": "gone",
                    "payload": {},
                },
            },
        )
        # The benchmark branch resolves its dataset at the boundary too.
        store.save(
            "gone-dataset",
            "-",
            "benchmark",
            {
                "jobId": "gone-dataset",
                "kind": "benchmark",
                "state": "completed",
                "config": {
                    "via": "api",
                    "endpoint": "benchmark-run",
                    "datasetPath": str(tmp_path / "gone.csv"),
                    "configuration": {},
                },
            },
        )

        assert client.post("/v1/jobs/gone-process/rerun").status_code == 409
        assert client.post("/v1/jobs/gone-batch/rerun").status_code == 409
        assert client.post("/v1/jobs/gone-enroll/rerun").status_code == 409
        assert client.post("/v1/jobs/gone-dataset/rerun").status_code == 422
        assert client.get("/v1/jobs/active").json() == {"active": False}


def test_upload_jobs_store_configs_but_refuse_replay(demo_config, tmp_path, tone_factory):
    audio = tone_factory("upload.wav", 190.0).read_bytes()
    with TestClient(create_app(demo_config)) as client:
        analysis = client.post(
            "/v1/analysis/batch",
            files=[("audio_files", ("upload.wav", audio, "audio/wav"))],
            data={"operation": "identify", "metric": "cosine", "relative_paths": "upload.wav"},
        )
        assert analysis.status_code == 200
        analysis_upload = _job_of_kind(client, "analysis")
        assert analysis_upload["config"] == {
            "via": "api",
            "endpoint": "analysis-batch-upload",
            "operation": "identify",
            "metric": "cosine",
            "allMetrics": False,
            "relativePaths": ["upload.wav"],
        }
        assert client.post(f"/v1/jobs/{analysis_upload['jobId']}/rerun").status_code == 422

        enroll = client.post(
            "/v1/enrollment/batch",
            files=[("audio_files", ("upload.wav", audio, "audio/wav"))],
            data={"source_type": "directory", "relative_paths": "alice/upload.wav"},
        )
        assert enroll.status_code == 200, enroll.text
        enroll_upload = _job_of_kind(client, "enroll")
        assert enroll_upload["config"] == {
            "via": "api",
            "endpoint": "enrollment-batch-upload",
            "sourceType": "directory",
            "relativePaths": ["alice/upload.wav"],
        }
        assert client.post(f"/v1/jobs/{enroll_upload['jobId']}/rerun").status_code == 422

        recording = client.post(
            "/v1/enrollment/recording",
            files=[("audio_file", ("call.wav", audio, "audio/wav"))],
            data={"recording_id": "544111", "display_name": "Call 1"},
        )
        # The synthetic tone has no usable speech for the recording pipeline,
        # so this launch fails — after its config was captured at the begin.
        assert recording.status_code == 422, recording.text
        recording_upload = _job_of_kind(client, "enroll")
        assert recording_upload["config"] == {
            "via": "api",
            "endpoint": "enrollment-recording-upload",
            "recordingId": "544111",
            "displayName": "Call 1",
            "fileName": "call.wav",
        }
        assert client.post(f"/v1/jobs/{recording_upload['jobId']}/rerun").status_code == 422


def test_ui_cards_and_forms_honor_api_launches_where_they_map(demo_config, tmp_path):
    """The UI offers Re-run/Edit for API launches only where it can honor them."""
    with TestClient(create_app(demo_config)) as client:
        source_id = _register_tone_source(client, tmp_path)
        store = client.app.state.job_store
        # A source enrollment maps onto the enroll form; the phone-folder
        # launch re-runs but has no form to take back; an upload launch
        # consumed its files with the request and is refused everywhere.
        store.save(
            "api-enroll",
            "-",
            "enroll",
            {
                "jobId": "api-enroll",
                "kind": "enroll",
                "state": "completed",
                "config": {
                    "via": "api",
                    "endpoint": "data-source-enroll",
                    "sourceId": source_id,
                    "payload": {"selection": "all", "speakerIds": []},
                },
            },
        )
        store.save(
            "api-gsm",
            "-",
            "enroll",
            {
                "jobId": "api-gsm",
                "kind": "enroll",
                "state": "completed",
                "config": {
                    "via": "api",
                    "endpoint": "gsm-enroll",
                    "directory": str(tmp_path / "gsm"),
                    "split": False,
                    "phoneNumbers": [],
                },
            },
        )
        store.save(
            "api-upload",
            "-",
            "enroll",
            {
                "jobId": "api-upload",
                "kind": "enroll",
                "state": "completed",
                "config": {
                    "via": "api",
                    "endpoint": "enrollment-batch-upload",
                    "sourceType": "directory",
                    "relativePaths": ["alice/upload.wav"],
                },
            },
        )

        # Cards: Re-run wherever the replay works, Edit only where a form
        # takes the stored values back.
        enroll_card = client.get("/ui/jobs?job=api-enroll")
        assert "/ui/jobs/api-enroll/rerun" in enroll_card.text
        assert "/ui/enroll?edit=api-enroll" in enroll_card.text
        gsm_card = client.get("/ui/jobs?job=api-gsm")
        assert "/ui/jobs/api-gsm/rerun" in gsm_card.text
        assert "?edit=api-gsm" not in gsm_card.text
        upload_card = client.get("/ui/jobs?job=api-upload")
        assert "/ui/jobs/api-upload/rerun" not in upload_card.text
        assert "?edit=api-upload" not in upload_card.text

        # Re-run relaunches the enrollment and lands back on its source page.
        rerun = client.post("/ui/jobs/api-enroll/rerun", follow_redirects=False)
        assert rerun.status_code == 303
        assert rerun.headers["location"].startswith(
            f"/ui/enroll?source={quote_plus(source_id)}&job="
        )
        # An upload launch is refused from the UI as from the REST endpoint.
        assert client.post("/ui/jobs/api-upload/rerun").status_code == 422

        # Edit prefills the mapped forms; the phone-folder launch, with no
        # form behind it, renders fresh.
        enroll_page = client.get("/ui/enroll?edit=api-enroll")
        assert enroll_page.status_code == 200
        assert "notice edit-context" in enroll_page.text
        assert "api-enroll" in enroll_page.text
        gsm_page = client.get("/ui/enroll?edit=api-gsm")
        assert gsm_page.status_code == 200
        assert "notice edit-context" not in gsm_page.text
        # The dashboard benchmark's stored options map back the same way.
        store.save(
            "api-bench",
            "-",
            "benchmark",
            {
                "jobId": "api-bench",
                "kind": "benchmark",
                "state": "completed",
                "config": {
                    "via": "api",
                    "endpoint": "benchmark-run",
                    "datasetPath": "__builtin_smoke__",
                    "configuration": {},
                },
            },
        )
        bench_page = client.get("/ui/admin/benchmarks?edit=api-bench")
        assert bench_page.status_code == 200
        assert "notice edit-context" in bench_page.text

        # The UI's own jobs still stop at the REST boundary in both kind shapes.
        store.save(
            "ui-analyze",
            "-",
            "analyze",
            {
                "jobId": "ui-analyze",
                "kind": "analyze",
                "state": "completed",
                "config": {"sourceId": "s1", "relativePath": "a.wav", "operation": "process"},
            },
        )
        store.save(
            "ui-enroll",
            "-",
            "enroll",
            {
                "jobId": "ui-enroll",
                "kind": "enroll",
                "state": "completed",
                "config": {"sourceId": "s1"},
            },
        )
        assert client.post("/v1/jobs/ui-analyze/rerun").status_code == 409
        assert client.post("/v1/jobs/ui-enroll/rerun").status_code == 409
