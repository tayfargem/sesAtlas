"""Unit tests for the request-scoped runtime dispatch in sa_app.api.runtime."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sa_app.api.inference_executor import InferenceRequest
from sa_app.api.jobs import JobBusyError, JobManager
from sa_app.api.playback import PlaybackStore
from sa_app.api.runtime import execute_request, run_inference, with_playback
from sa_app.config.assembly import ApplicationConfig
from sa_core.types import DiarizedSegment


class _StubPipeline:
    def diarize(self, path):  # type: ignore[no-untyped-def]
        return [DiarizedSegment(0.0, 1.0, "A")]


class _StubState:
    """The slice of ServiceState that current_services touches outside a request."""

    def __init__(self, config: ApplicationConfig, runtime: SimpleNamespace) -> None:
        self.config = config
        self._runtime = runtime

    def get(self) -> SimpleNamespace:
        return self._runtime


def _inline_state() -> _StubState:
    config = ApplicationConfig()
    config.api.inference_executor = "inline"
    return _StubState(config, SimpleNamespace(pipeline=_StubPipeline()))


def test_execute_request_runs_inline_and_camelizes_the_payload():
    payload = execute_request(_inline_state(), InferenceRequest(operation="diarize", path="a.wav"))
    assert payload == {"segments": [{"startSeconds": 0.0, "endSeconds": 1.0, "speakerLabel": "A"}]}


def test_run_inference_returns_payload_and_releases_the_job_slot():
    state = _inline_state()
    manager = JobManager()

    payload = run_inference(state, manager, InferenceRequest(operation="diarize", path="a.wav"))

    assert payload["segments"][0]["speakerLabel"] == "A"
    assert manager.snapshot() is None


def test_run_inference_reports_busy_while_another_job_holds_the_slot():
    state = _inline_state()
    manager = JobManager()
    manager.begin("benchmark", 1)

    with pytest.raises(JobBusyError):
        run_inference(state, manager, InferenceRequest(operation="diarize", path="a.wav"))

    manager.finish()
    assert manager.snapshot() is None


def test_with_playback_retains_the_audio_and_adds_the_token(tmp_path):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"RIFF")
    store = PlaybackStore(60)
    try:
        payload = with_playback(store, {"speakers": []}, audio)
        assert payload["playbackToken"]
    finally:
        store.close()
