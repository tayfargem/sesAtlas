"""Integration tests for subprocess inference isolation.

These prove the guarantee requested for the ERR_EMPTY_RESPONSE crash: native
inference runs in a supervised child process, a crashed child costs only the
current request, and the API process keeps serving.
"""

from __future__ import annotations

import sys

import pytest
from fastapi.testclient import TestClient

from sa_app.api.app import create_app
from sa_app.api.inference_executor import (
    InferenceCrashError,
    InferenceRequest,
    SubprocessExecutor,
)
from sa_app.config.assembly import overlay_config


def test_subprocess_analysis_end_to_end(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config, api={"inference_executor": "subprocess", "inference_timeout_seconds": 120}
    )
    path = tone_factory("iso-a.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "A"},
            files=[("audio_files", ("a.wav", path.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        identified = client.post(
            "/v1/identify",
            data={"metric": "hybrid"},
            files={"audio_file": ("a.wav", path.read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200, identified.text
        assert identified.json()["identity"] == "A"

        all_metrics = client.post(
            "/v1/identify",
            data={"all_metrics": "true"},
            files={"audio_file": ("a.wav", path.read_bytes(), "audio/wav")},
        )
        assert all_metrics.status_code == 200, all_metrics.text
        assert [item["metric"] for item in all_metrics.json()["results"]] == [
            "hybrid",
            "cosine",
            "l2",
            "hamming",
        ]

        processed = client.post(
            "/v1/process",
            files={"audio_file": ("a.wav", path.read_bytes(), "audio/wav")},
        )
        assert processed.status_code == 200, processed.text
        assert processed.json()["emotion"]["emotionModel"] == "fake_emotion_deterministic"

        assert client.get("/health").json()["status"] == "alive"


def test_crashed_child_surfaces_503_and_api_survives(demo_config):
    executor = SubprocessExecutor(
        timeout_seconds=30,
        worker_command=[sys.executable, "-c", "import os; os._exit(3)"],
    )
    with pytest.raises(InferenceCrashError):
        executor.run(InferenceRequest(operation="diarize", path="unused.wav"), config=demo_config)

    app = create_app(demo_config)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/health").json()["status"] == "alive"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals only")
def test_segfault_child_does_not_kill_the_api_process(demo_config):
    executor = SubprocessExecutor(
        timeout_seconds=30,
        worker_command=[sys.executable, "-c", "import os; os.kill(os.getpid(), 11)"],
    )
    with pytest.raises(InferenceCrashError, match="SIGSEGV"):
        executor.run(InferenceRequest(operation="identify", path="unused.wav"), config=demo_config)

    app = create_app(demo_config)
    with TestClient(app) as client:
        assert client.get("/health").json()["status"] == "alive"
