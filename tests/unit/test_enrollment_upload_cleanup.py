"""Temp-file cleanup on the multipart enrollment endpoint.

`POST /v1/enrollment` writes each uploaded file to a NamedTemporaryFile before
processing; the guarantee under test is that a failure on a later upload in the
same request cannot leak the files already written for the earlier ones.
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import soundfile as sf
from config_factory import updated
from fastapi.testclient import TestClient

import sa_app.api.routers.enrollment as enrollment_router
import sa_app.api.runtime as runtime_module
from sa_app.api.app import create_app


def _tone_bytes(seconds: float = 0.2) -> bytes:
    sample_rate = 16000
    time = np.arange(int(sample_rate * seconds), dtype=np.float32) / sample_rate
    tone = (0.3 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    buffer = io.BytesIO()
    sf.write(buffer, tone, sample_rate, format="WAV")
    return buffer.getvalue()


def test_enrollment_cleans_uploads_when_a_later_file_is_rejected(demo_config, monkeypatch):
    """A rejected Nth upload must not leak the temp files already written.

    The upload loop used to run before the endpoint's try/finally, so a 413 on
    the second file left the first upload's temp audio on disk indefinitely.
    """
    good = _tone_bytes()
    big = good + b"\0" * 1024
    created: list[Path] = []
    original_save = enrollment_router.save_upload

    async def tracking_save(upload, max_bytes: int) -> Path:
        path = await original_save(upload, max_bytes)
        created.append(path)
        return path

    monkeypatch.setattr(enrollment_router, "save_upload", tracking_save)
    demo_config = updated(demo_config, api={"max_upload_bytes": len(good)})

    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/v1/enrollment",
            data={"speaker_id": "alice"},
            files=[
                ("audio_files", ("a.wav", good, "audio/wav")),
                ("audio_files", ("b.wav", big, "audio/wav")),
            ],
        )

    assert response.status_code == 413
    assert len(created) == 1, "the rejected upload must not reach the disk"
    assert not created[0].exists(), "the accepted upload's temp file leaked"


def test_async_enrollment_resolves_services_off_the_event_loop(demo_config, monkeypatch):
    """B29 regression guard: the async enroll endpoints must resolve services
    inside the threadpool worker. The first resolution loads the models, so
    resolving on the event loop would block every other request behind it."""
    import threading

    loop_threads: list[int] = []
    service_threads: list[int] = []
    original_save = enrollment_router.save_upload
    original_services = runtime_module.current_services

    async def tracking_save(upload, max_bytes: int) -> Path:
        loop_threads.append(threading.get_ident())
        return await original_save(upload, max_bytes)

    def tracking_services(state):
        service_threads.append(threading.get_ident())
        return original_services(state)

    monkeypatch.setattr(enrollment_router, "save_upload", tracking_save)
    monkeypatch.setattr(runtime_module, "current_services", tracking_services)

    # Force inline mode: it is the only mode that resolves services in the
    # parent process, which is what this regression guard exercises.
    demo_config = updated(demo_config, api={"inference_executor": "inline"})
    tone = _tone_bytes()
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/v1/enrollment",
            data={"speaker_id": "alice"},
            files=[("audio_files", ("a.wav", tone, "audio/wav"))],
        )

    assert response.status_code == 200
    assert loop_threads, "the upload spy never ran on the event loop"
    assert service_threads, "the services spy never ran"
    assert set(service_threads).isdisjoint(loop_threads), (
        "current_services ran on the event loop thread"
    )
