"""UI tests for the import panel on the analyse screen.

The panel's contract is that an import is *staged*, not analysed: it lands in the
imports source and the operator returns to the ordinary analyse form pointed at that
file. These tests pin that redirect, the two feature flags, and that a rejected import
re-renders the screen with an actionable message instead of losing the controls.
"""

from __future__ import annotations

import io
import tempfile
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


def _prepare(demo_config, tmp_path: Path):
    """Derive the import-ready config: staging under tmp, tmp on the allowlist."""
    return updated(
        demo_config,
        paths={"imports": tmp_path / "imports"},
        api={"allowed_data_roots": [tmp_path]},
        audio={"transcoder": "sndfile"},
    )


def test_the_panel_is_rendered_on_the_analyse_screen(demo_config, tmp_path: Path) -> None:
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/analyze").text

    assert 'action="/ui/imports/upload"' in page
    assert 'enctype="multipart/form-data"' in page


def test_the_url_form_is_present_by_default(demo_config, tmp_path: Path) -> None:
    """URL import ships enabled; the SSRF screen still gates what it may fetch."""
    demo_config = _prepare(demo_config, tmp_path)
    assert demo_config.api.import_url_enabled is True
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/analyze").text

    assert 'action="/ui/imports/url"' in page


def test_the_url_form_is_absent_when_disabled(demo_config, tmp_path: Path) -> None:
    """An operator who refuses server-side fetches still gets the upload form."""
    demo_config = _prepare(demo_config, tmp_path)
    demo_config = updated(demo_config, api={"import_url_enabled": False})
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/analyze").text

    assert 'action="/ui/imports/url"' not in page


def test_the_panel_is_rendered_on_the_sources_screen(demo_config, tmp_path: Path) -> None:
    """The sources screen is the other place audio is brought in, so it shares the panel."""
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/sources").text

    assert 'action="/ui/imports/upload"' in page
    # The hidden field is what tells the shared panel where to return, and the
    # sources screen must claim itself rather than fall back to analyse.
    assert 'name="return_to" value="sources"' in page


def test_the_sources_url_form_appears_once_enabled(demo_config, tmp_path: Path) -> None:
    demo_config = _prepare(demo_config, tmp_path)
    demo_config = updated(demo_config, api={"import_url_enabled": True})
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/sources").text

    assert 'action="/ui/imports/url"' in page


def test_a_sources_import_redirects_back_to_sources_with_a_notice(
    demo_config, tmp_path: Path
) -> None:
    """From the sources screen the outcome is the source list, not the analyse form."""
    demo_config = _prepare(demo_config, tmp_path)
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/ui/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
            data={"return_to": "sources"},
            follow_redirects=False,
        )

    assert response.status_code == 303, response.text
    assert response.headers["location"] == "/ui/sources?notice=imported"
    assert (tmp_path / "imports" / "kayit.wav").is_file()

    with TestClient(app) as client:
        client.cookies.set("sesatlas-lang", "en")
        page = client.get(response.headers["location"]).text
    assert "The file was imported into the imports source." in page


def test_a_sources_import_rejection_keeps_the_sources_screen(demo_config, tmp_path: Path) -> None:
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/imports/upload", data={"return_to": "sources"}, follow_redirects=False
        )

    assert response.status_code == 422
    # The register form proves it re-rendered sources, not analyse, and the import
    # panel is still there so the operator can retry.
    assert 'id="source-form"' in response.text
    assert 'id="analysis-file"' not in response.text
    assert 'action="/ui/imports/upload"' in response.text


def test_an_unknown_return_to_falls_back_to_the_analyse_screen(demo_config, tmp_path: Path) -> None:
    """The hidden field is advisory, so a forged value cannot pick an arbitrary page."""
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
            data={"return_to": "/ui/admin/settings"},
            follow_redirects=False,
        )

    assert response.status_code == 303, response.text
    assert response.headers["location"].startswith("/ui/analyze?")


def test_an_m4a_upload_lands_as_a_readable_file(demo_config, tmp_path: Path) -> None:
    """The full loop an operator sees: pick an m4a, get back a file they can analyse."""
    import shutil
    import subprocess

    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is not installed on this host")
    demo_config = _prepare(demo_config, tmp_path)
    demo_config = updated(demo_config, audio={"transcoder": "ffmpeg"})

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
        payload = produced.read_bytes()

    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/ui/imports/upload",
            files={"audio": ("phone.m4a", payload, "audio/mp4")},
            follow_redirects=False,
        )
    assert response.status_code == 303, response.text

    staged = list((tmp_path / "imports").glob("phone*.flac"))
    assert len(staged) == 1, "the import must be normalised to a readable container"
    from sa_core.audio import load_audio

    assert load_audio(staged[0]).duration_seconds > 0.5


def test_the_panel_disappears_when_import_is_off(demo_config, tmp_path: Path) -> None:
    demo_config = _prepare(demo_config, tmp_path)
    demo_config = updated(demo_config, api={"import_enabled": False})
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/analyze").text

    assert 'action="/ui/imports/upload"' not in page


def test_an_upload_redirects_to_the_analyse_screen_with_that_file(
    demo_config, tmp_path: Path
) -> None:
    """The run is launched by the ordinary form, so the redirect must select the file."""
    demo_config = _prepare(demo_config, tmp_path)
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/ui/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
            follow_redirects=False,
        )

    assert response.status_code == 303, response.text
    location = response.headers["location"]
    assert location.startswith("/ui/analyze?")
    assert "file=kayit.wav" in location
    assert "notice=imported" in location
    assert (tmp_path / "imports" / "kayit.wav").is_file()

    # And the analyse screen opened on that file rather than the first one.
    with TestClient(app) as client:
        page = client.get(location).text
    assert '<option value="kayit.wav" selected>' in page


def test_a_posting_without_a_file_is_refused_with_a_message(demo_config, tmp_path: Path) -> None:
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        response = client.post("/ui/imports/upload", data={})

    assert response.status_code == 422
    assert "error" in response.text or "alert" in response.text


def test_an_undecodable_upload_explains_itself_in_the_page(demo_config, tmp_path: Path) -> None:
    """An operator must be told which setting to change, not shown a bare failure."""
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/imports/upload",
            files={"audio": ("phone.m4a", b"\x00\x00\x00\x20ftypM4A junk", "audio/mp4")},
        )

    assert response.status_code == 422
    assert "audio.transcoder" in response.text
    # The form survives the rejection, so the operator can retry immediately.
    assert 'action="/ui/imports/upload"' in response.text


def test_url_import_through_the_ui_is_refused_while_disabled(demo_config, tmp_path: Path) -> None:
    demo_config = _prepare(demo_config, tmp_path)
    demo_config = updated(demo_config, api={"import_url_enabled": False})
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/imports/url", data={"url": "https://youtu.be/abc"}, follow_redirects=False
        )

    assert response.status_code == 403
    assert "import_url_enabled" in response.text


def test_a_private_address_is_refused_in_the_page(demo_config, tmp_path: Path) -> None:
    demo_config = _prepare(demo_config, tmp_path)
    demo_config = updated(demo_config, api={"import_url_enabled": True})
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/imports/url",
            data={"url": "http://169.254.169.254/latest/meta-data/"},
            follow_redirects=False,
        )

    assert response.status_code == 422
    assert "non-public" in response.text


def test_an_import_outside_the_allowed_roots_is_refused(demo_config, tmp_path: Path) -> None:
    demo_config = updated(
        demo_config,
        paths={"imports": tmp_path / "outside"},
        api={"allowed_data_roots": [tmp_path / "elsewhere"]},
    )
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
        )

    assert response.status_code == 422
    assert "allowed_data_roots" in response.text
    assert not (tmp_path / "outside").exists()


# --- Enrol import: the file is staged under a speaker subfolder -------------------
#
# Enrolment reads speaker *subfolders* (``entries_from_directory`` ignores files at
# the source root), so an import made to enrol has to name the speaker it belongs to.
# The shared panel sends that id only on the enrol screen; the tests below pin both
# the extra field and the staging/redirect it drives.


def test_the_panel_is_rendered_on_the_enrol_screen(demo_config, tmp_path: Path) -> None:
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/enroll").text

    assert 'action="/ui/imports/upload"' in page
    assert 'name="return_to" value="enroll"' in page
    # The enrol panel asks for the speaker the file belongs to; the other screens
    # pick a single file, so they must not offer it.
    assert 'name="speaker"' in page


def test_the_analyse_and_sources_screens_do_not_ask_for_a_speaker(
    demo_config, tmp_path: Path
) -> None:
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        assert 'name="speaker"' not in client.get("/ui/analyze").text
        assert 'name="speaker"' not in client.get("/ui/sources").text


def test_an_enrol_upload_stages_under_the_speaker_folder(demo_config, tmp_path: Path) -> None:
    """The import becomes a speaker folder the enrol screen can read and list."""
    from sa_app.data_sources import folder_inventory
    from sa_speaker.enrollment.batch import entries_from_directory

    demo_config = _prepare(demo_config, tmp_path)
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/ui/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
            data={"return_to": "enroll", "speaker": "ayse"},
            follow_redirects=False,
        )

    assert response.status_code == 303, response.text
    location = response.headers["location"]
    assert location.startswith("/ui/enroll?")
    assert "source=" in location
    assert "notice=imported" in location

    root = tmp_path / "imports"
    assert (root / "ayse" / "kayit.wav").is_file()
    assert not (root / "kayit.wav").exists(), "an enrol import must not land flat"

    assert [item["speakerId"] for item in folder_inventory(root)] == ["ayse"]
    entries = entries_from_directory(root)
    assert [entry.speaker_id for entry in entries] == ["ayse"]

    # It opens the imports source with the new speaker ready to tick.
    with TestClient(app) as client:
        page = client.get(location).text
    assert 'value="ayse"' in page


def test_an_enrol_import_without_a_speaker_is_refused(demo_config, tmp_path: Path) -> None:
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        client.cookies.set("sesatlas-lang", "en")
        response = client.post(
            "/ui/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
            data={"return_to": "enroll"},
        )

    assert response.status_code == 422
    assert "speaker id is required" in response.text
    assert not (tmp_path / "imports" / "kayit.wav").exists()


def test_an_enrol_url_import_without_a_speaker_is_refused_before_fetching(
    demo_config, tmp_path: Path
) -> None:
    """The speaker check runs before any network fetch, so it stays offline."""
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        client.cookies.set("sesatlas-lang", "en")
        response = client.post(
            "/ui/imports/url",
            data={"url": "https://example.com/voice.mp3", "return_to": "enroll"},
        )

    assert response.status_code == 422
    assert "speaker id is required" in response.text


def test_a_traversal_speaker_id_is_refused(demo_config, tmp_path: Path) -> None:
    """The speaker id is untrusted and becomes a directory name: traversal must die."""
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
            data={"return_to": "enroll", "speaker": "a/../escape"},
        )

    assert response.status_code == 422
    assert "Invalid speaker id" in response.text
    assert not (tmp_path.parent / "escape").exists()


def test_a_relative_speaker_id_is_refused(demo_config, tmp_path: Path) -> None:
    """A name that only looks like navigation is refused before any path is built."""
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
            data={"return_to": "enroll", "speaker": ".."},
        )

    assert response.status_code == 422
    assert not (tmp_path / "imports" / "kayit.wav").exists()


def test_an_enrol_import_notice_is_shown_on_the_enrol_screen(demo_config, tmp_path: Path) -> None:
    demo_config = _prepare(demo_config, tmp_path)
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/imports/upload",
            files={"audio": ("kayit.wav", _wav_bytes(), "audio/wav")},
            data={"return_to": "enroll", "speaker": "ayse"},
            follow_redirects=False,
        )
        client.cookies.set("sesatlas-lang", "en")
        page = client.get(response.headers["location"]).text

    assert "The file was imported into the imports source." in page
