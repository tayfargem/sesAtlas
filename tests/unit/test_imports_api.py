"""Boundary tests for the import endpoints.

The service layer is covered in ``test_audio_import.py``; this pins the HTTP contract:
status codes, the allowlist refusal, the feature flags and the error-to-status mapping.
No network access and no ffmpeg invocation: the transcoder is exercised through a
readable WAV, and the undecodable case is covered at the service level.
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from config_factory import updated
from fastapi.testclient import TestClient

from sa_app.api.app import create_app


def _wav_bytes(seconds: float = 0.5, sample_rate: int = 16000) -> bytes:
    buffer = io.BytesIO()
    sf.write(
        buffer,
        np.zeros(int(seconds * sample_rate), dtype="float32"),
        sample_rate,
        format="WAV",
    )
    return buffer.getvalue()


def _aac_bytes() -> bytes:
    """A real AAC-in-MP4 payload, which libsndfile cannot decode."""
    import shutil
    import subprocess
    import tempfile

    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is not installed on this host")
    with tempfile.TemporaryDirectory() as staging:
        produced = Path(staging) / "phone.m4a"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "quiet",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=1",
                "-c:a",
                "aac",
                str(produced),
            ],
            check=True,
        )
        return produced.read_bytes()


def test_an_m4a_upload_is_normalised_when_ffmpeg_is_selected(demo_config, tmp_path: Path) -> None:
    """The end-to-end proof that an import makes an otherwise undecodable file usable."""
    demo_config = updated(
        demo_config,
        paths={"imports": tmp_path / "imports"},
        api={"allowed_data_roots": [tmp_path]},
        audio={"transcoder": "ffmpeg"},
    )

    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/v1/imports/upload",
            files={"audio": ("phone.m4a", _aac_bytes(), "audio/mp4")},
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["transcoded"] is True
    # The staged file is now something the analysis path can actually read.
    from sa_core.audio import load_audio

    audio = load_audio(tmp_path / "imports" / body["relativePath"])
    assert audio.duration_seconds > 0.5
    # And it resolves as an ordinary data-source file.
    assert app.state.data_sources.resolve_audio(body["sourceId"], body["relativePath"]).is_file()


def _client(config):
    return TestClient(create_app(config))


def test_an_upload_returns_an_addressable_source_pair(demo_config, tmp_path: Path) -> None:
    """The response must be usable by /ui/analyze without any import-specific handling."""
    demo_config = updated(
        demo_config,
        paths={"imports": tmp_path / "imports"},
        api={"allowed_data_roots": [tmp_path]},
        audio={"transcoder": "sndfile"},
    )

    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/v1/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["sourceId"]
    assert body["relativePath"].endswith(".wav")
    assert body["transcoded"] is False
    assert (tmp_path / "imports" / body["relativePath"]).is_file()

    # The pair must resolve through the live registry, exactly as an analysis run does.
    resolved = app.state.data_sources.resolve_audio(body["sourceId"], body["relativePath"])
    assert resolved == tmp_path / "imports" / body["relativePath"]


def test_an_upload_outside_the_allowed_roots_is_refused(demo_config, tmp_path: Path) -> None:
    """Staging a file the analyse pipeline would reject would be a silent dead end."""
    demo_config = updated(
        demo_config,
        paths={"imports": tmp_path / "outside"},
        api={"allowed_data_roots": [tmp_path / "somewhere-else"]},
    )

    with _client(demo_config) as client:
        response = client.post(
            "/v1/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
        )

    assert response.status_code == 422
    assert "allowed_data_roots" in response.json()["detail"]
    assert not (tmp_path / "outside").exists()


def test_an_over_sized_upload_is_refused(demo_config, tmp_path: Path) -> None:
    demo_config = updated(
        demo_config,
        paths={"imports": tmp_path / "imports"},
        api={"allowed_data_roots": [tmp_path], "max_upload_bytes": 1024},
    )

    with _client(demo_config) as client:
        response = client.post(
            "/v1/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(seconds=1.0), "audio/wav")},
        )

    assert response.status_code == 413


def test_import_can_be_turned_off_entirely(demo_config, tmp_path: Path) -> None:
    demo_config = updated(
        demo_config,
        paths={"imports": tmp_path / "imports"},
        api={"allowed_data_roots": [tmp_path], "import_enabled": False},
    )

    with _client(demo_config) as client:
        response = client.post(
            "/v1/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
        )

    assert response.status_code == 503


def test_url_import_is_on_by_default(demo_config) -> None:
    """URL import ships enabled; turning it off refuses the request outright."""
    assert demo_config.api.import_url_enabled is True
    demo_config = updated(demo_config, api={"import_url_enabled": False})
    with _client(demo_config) as client:
        response = client.post("/v1/imports/url", json={"url": "https://example.com/a.mp3"})

    assert response.status_code == 403


def test_a_url_pointing_at_a_private_address_is_refused(demo_config, tmp_path: Path) -> None:
    """The SSRF screen runs before anything is fetched, even with the feature enabled."""
    demo_config = updated(
        demo_config,
        paths={"imports": tmp_path / "imports"},
        api={"allowed_data_roots": [tmp_path], "import_url_enabled": True},
    )

    with _client(demo_config) as client:
        response = client.post(
            "/v1/imports/url", json={"url": "http://169.254.169.254/latest/meta-data/"}
        )

    assert response.status_code == 422
    assert "non-public" in response.json()["detail"]


def test_a_non_http_url_is_refused(demo_config, tmp_path: Path) -> None:
    demo_config = updated(
        demo_config,
        paths={"imports": tmp_path / "imports"},
        api={"allowed_data_roots": [tmp_path], "import_url_enabled": True},
    )

    with _client(demo_config) as client:
        response = client.post("/v1/imports/url", json={"url": "file:///etc/passwd"})

    assert response.status_code == 422
    assert "http" in response.json()["detail"]


@pytest.mark.parametrize("body", [{}, {"url": ""}, {"url": "https://x.com", "extra": 1}])
def test_a_malformed_url_body_is_a_422(demo_config, body: dict) -> None:
    demo_config = updated(demo_config, api={"import_url_enabled": True})
    with _client(demo_config) as client:
        response = client.post("/v1/imports/url", json=body)

    assert response.status_code == 422


def test_a_missing_transcoder_names_the_setting(demo_config, tmp_path: Path) -> None:
    """An unreadable container must say what to configure, not leak a 500."""
    demo_config = updated(
        demo_config,
        paths={"imports": tmp_path / "imports"},
        api={"allowed_data_roots": [tmp_path]},
        audio={"transcoder": "sndfile"},
    )

    with _client(demo_config) as client:
        response = client.post(
            "/v1/imports/upload",
            files={"audio": ("phone.m4a", b"\x00\x00\x00\x20ftypM4A junk", "audio/mp4")},
        )

    assert response.status_code == 503
    assert "audio.transcoder" in response.json()["detail"]


def test_an_empty_upload_is_refused(demo_config, tmp_path: Path) -> None:
    demo_config = updated(
        demo_config, paths={"imports": tmp_path / "imports"}, api={"allowed_data_roots": [tmp_path]}
    )

    with _client(demo_config) as client:
        response = client.post(
            "/v1/imports/upload", files={"audio": ("empty.wav", b"", "audio/wav")}
        )

    assert response.status_code == 422
