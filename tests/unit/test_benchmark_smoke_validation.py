"""Validation of the builtin smoke benchmark's metric override.

An unknown metric used to escape as a bare KeyError (HTTP 500) with the job
handle never failed; it must answer 422 and leave no dangling job.
"""

from __future__ import annotations

from typing import get_args

from fastapi.testclient import TestClient

from sa_app.api.app import create_app
from sa_speaker.config import MatchingMetric


def test_builtin_smoke_rejects_unknown_metric_with_422(demo_config):
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/v1/benchmarks/run",
            json={"datasetPath": "__builtin_smoke__", "configuration": {"metric": "bogus"}},
        )
        assert response.status_code == 422
        assert "bogus" in response.json()["detail"]
        assert client.get("/v1/jobs/active").json() == {"active": False}


def test_builtin_smoke_accepts_every_supported_metric(demo_config):
    with TestClient(create_app(demo_config)) as client:
        for metric in get_args(MatchingMetric):
            response = client.post(
                "/v1/benchmarks/run",
                json={
                    "datasetPath": "__builtin_smoke__",
                    "configuration": {"metric": metric, "testRuns": 2, "warmupRuns": 0},
                },
            )
            assert response.status_code == 200, response.text
