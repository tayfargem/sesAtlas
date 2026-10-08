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
from fastapi.testclient import TestClient

import sa_app.api.routers.enrollment as enrollment_router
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
    demo_config.api.max_upload_bytes = len(good)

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
