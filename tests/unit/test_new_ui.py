"""Route and progressive-enhancement tests for the Jinja operator UI."""

import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
import soundfile as sf
from config_factory import updated
from fastapi.testclient import TestClient

from sa_app.api.app import create_app
from sa_app.api.serializers import serialize
from sa_app.api.workflows import safe_ui_result
from sa_app.benchmark import save_benchmark_run
from sa_app.ui.advanced_settings import iter_advanced_fields
from sa_app.ui.i18n import translate


def _readiness_counts(page: str) -> tuple[int, int]:
    """Pull the `Kaynak: ready/total hazır` figures out of the workspace hero."""
    match = re.search(r"Kaynak: (\d+)/(\d+) hazır", page)
    assert match, "the workspace did not render source readiness"
    return int(match.group(1)), int(match.group(2))


def test_new_workspace_renders_packaged_shell_and_asset(demo_config):
    with TestClient(create_app(demo_config)) as client:
        response = client.get("/ui/workspace")

    assert response.status_code == 200
    assert "Operatör çalışma alanı" in response.text
    assert "/ui/sources" in response.text
    assert "/ui/assets/app.css" in response.text
    assert "<style>" not in response.text
    assert "window.sesatlasWorkspace" not in response.text

    with TestClient(create_app(demo_config)) as client:
        asset = client.get("/ui/assets/app.css")
    assert asset.status_code == 200
    assert asset.headers["content-type"].startswith("text/css")
    assert ".workflow" in asset.text


def test_workspace_summarises_the_latest_completed_result(demo_config):
    with TestClient(create_app(demo_config)) as client:
        app = client.app
        app.state.job_store.save(
            "older-result",
            "-",
            "analyze",
            {
                "jobId": "older-result",
                "kind": "analyze",
                "state": "completed",
                "currentFile": "alice/sample.wav",
                "result": {"candidates": []},
            },
        )
        # A newer job without a result must not hide the resumable one.
        app.state.job_store.save(
            "newer-running",
            "-",
            "enroll",
            {
                "jobId": "newer-running",
                "kind": "enroll",
                "state": "running",
                "currentFile": "bob/one.wav",
            },
        )
        page = client.get("/ui/workspace")

    assert page.status_code == 200
    assert "Son sonuç" in page.text
    assert "/ui/jobs?job=older-result" in page.text
    assert "alice/sample.wav" in page.text
    assert "newer-running" not in page.text


def test_workspace_reports_source_readiness_and_catalog_coverage(demo_config, tmp_path):
    source_root = tmp_path / "readiness-recordings"
    speaker_root = source_root / "alice"
    speaker_root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate * 2, dtype=np.float32) / sample_rate
    tone = (0.25 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(speaker_root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        empty = client.get("/ui/workspace")
        assert _readiness_counts(empty.text)[0] == 0
        assert "Katalog: henüz konuşmacı yok" in empty.text

        added = client.post(
            "/v1/data-sources",
            json={"name": "Readiness recordings", "path": str(source_root), "sourceType": "folder"},
        )
        source_id = added.json()["source"]["id"]
        enrollment = client.post(
            "/ui/enroll",
            data={"source_id": source_id, "selection": "all"},
            follow_redirects=False,
        )
        assert enrollment.status_code == 303

        empty_total = _readiness_counts(empty.text)[1]
        ready = client.get("/ui/workspace")
        added_ready, added_total = _readiness_counts(ready.text)
        # The new folder is counted and is enabled.
        assert added_ready > 0
        assert added_total > empty_total
        assert "Katalog: 1/1 konuşmacı" in ready.text

        client.post(f"/ui/sources/{source_id}/toggle", follow_redirects=False)
        disabled = client.get("/ui/workspace")
        disabled_ready, disabled_total = _readiness_counts(disabled.text)
        # Disabling the folder drops exactly one ready source, not the total.
        assert disabled_ready == added_ready - 1
        assert disabled_total == added_total


def test_ui_result_sanitizer_removes_paths_from_nested_job_results():
    result = safe_ui_result(
        {
            "source": "/srv/private/recordings",
            "items": [{"artifactPath": "/srv/private/one.wav"}],
        },
        source_id="source-1",
        relative_path="alice/one.wav",
    )

    assert result["source"] == "recordings"
    assert result["items"][0]["artifactPath"] == "one.wav"
    assert result["audioUrl"].endswith("path=alice%2Fone.wav")

    enrollment = safe_ui_result(
        {"source": "/srv/private/recordings"},
        source_id="source-1",
        relative_path="",
        include_audio_url=False,
    )
    assert enrollment == {"source": "recordings"}


def test_serialize_and_ui_sanitizer_handle_path_values():
    serialized = serialize({"source_path": Path("/srv/private/recordings")})

    assert serialized == {"sourcePath": "/srv/private/recordings"}
    cleaned = safe_ui_result(
        serialize({"items": [{"artifact_path": Path("/srv/private/one.wav")}]}),
        source_id="source-1",
        relative_path="",
        include_audio_url=False,
    )
    assert cleaned == {"items": [{"artifactPath": "one.wav"}]}


def test_legacy_tab_links_redirect_to_path_based_pages(demo_config):
    with TestClient(create_app(demo_config)) as client:
        register = client.get("/ui/workspace?tab=register&source=source-1", follow_redirects=False)
        analysis = client.get("/ui/tools", follow_redirects=False)
        integrity = client.get("/ui/library?tab=coherence&source=source-1", follow_redirects=False)

    assert register.status_code == 307
    assert register.headers["location"] == "/ui/enroll?source=source-1"
    assert analysis.headers["location"] == "/ui/analyze"
    assert integrity.headers["location"] == "/ui/catalog?source=source-1#integrity"


def test_job_detail_renders_list_results_and_exports_them(demo_config):
    with TestClient(create_app(demo_config)) as client:
        app = client.app
        app.state.job_store.save(
            "list-result",
            "-",
            "enroll",
            {
                "jobId": "list-result",
                "kind": "enroll",
                "state": "completed",
                "current": "done",
                "result": [{"status": "ENROLLED", "speakerId": "alice"}],
            },
        )
        page = client.get("/ui/jobs?job=list-result")
        export = client.get("/ui/jobs/list-result/export.csv")

    assert page.status_code == 200
    assert "İş sonucu" in page.text
    assert export.status_code == 200
    assert "alice" in export.text


def test_catalog_live_search_trigger_covers_the_inactive_checkbox(demo_config):
    """Toggling `includeInactive` must re-query without a manual submit.

    htmx resolves a `from:` selector to a single element, and the bare
    `find input` resolved to the search box only, so the checkbox sat dead
    until the operator typed. Each trigger clause is scoped to the control it
    belongs to: typing is debounced on the query box, the checkbox toggles
    immediately through its own `change` clause.
    """
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/catalog")

    assert page.status_code == 200
    body = page.text
    assert (
        'hx-trigger="input delay:300ms from:#catalog-query, '
        'change from:find input[type=checkbox], search from:#catalog-query"' in body
    )
    # The ambiguous first-match scoping that silenced the checkbox is gone.
    assert "from:find input," not in body


def test_workspace_has_no_fake_state_checklist(demo_config):
    """The old "first check" card showed static ✓/→ marks that never changed.

    It duplicated the workflow steps with marks that pretended to be state; the
    hero's live readiness figures and the workflow steps carry the real setup
    state, and a configuration warning is now a page-level notice.
    """
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/workspace")

    assert page.status_code == 200
    assert "check-list" not in page.text
    assert "İlk kontrol" not in page.text
    # What replaced it is still there: the workflow and the live figures.
    assert 'class="workflow"' in page.text
    match = re.search(r"Kaynak: (\d+)/(\d+) hazır", page.text)
    assert match, "the workspace hero did not render source readiness"


def test_job_detail_aligns_timelines_and_columns(demo_config):
    """The two time-aligned strips share the media block; outcome sits beside transcript.

    The sentiment strip used to live inside the emotion section, several screens
    below the speaker timeline it is scaled against, and every result block
    stacked in one column so the player and the transcript were far apart.
    """
    result = {
        "audioUrl": "/v1/playback/token",
        "speakers": [
            {
                "identity": "alice",
                "similarity": 0.93,
                "metric": "cosine",
                "decision": "MATCH",
                "candidates": [{"speakerId": "alice", "similarity": 0.93}],
                "segments": [
                    {"startSeconds": 0.0, "endSeconds": 2.0, "speakerLabel": "SPEAKER_00"}
                ],
            }
        ],
        "emotion": {
            "tracks": [
                {
                    "speakerLabel": "SPEAKER_00",
                    "windows": [
                        {
                            "startSeconds": 0.0,
                            "endSeconds": 2.0,
                            "summary": {"dominantEmotion": "joy", "dominantSentiment": "positive"},
                        }
                    ],
                }
            ]
        },
        "transcript": {
            "language": "tr",
            "segments": [
                {"startSeconds": 0.0, "endSeconds": 1.2, "text": "merhaba", "confidence": 0.9}
            ],
        },
    }
    with TestClient(create_app(demo_config)) as client:
        client.app.state.job_store.save(
            "aligned-result",
            "-",
            "analyze",
            {
                "jobId": "aligned-result",
                "kind": "analyze",
                "state": "completed",
                "result": result,
            },
        )
        page = client.get("/ui/jobs?job=aligned-result")

    assert page.status_code == 200
    body = page.text
    # Both time-aligned strips live inside the media block, in scale order.
    media = re.search(r'<div class="media-preview">.*?</div>\s*<audio', body, re.S)
    assert media, "the media preview block did not render"
    assert "speaker-timeline" in media.group(0)
    assert "sentiment-strip" in media.group(0)
    assert media.group(0).index("speaker-timeline") < media.group(0).index("sentiment-strip")
    # The strip moved out of the emotion section: it appears exactly once.
    assert body.count("data-sentiment-strip") == 1
    # Outcome and transcript are the two columns of the result grid.
    assert '<div class="result-columns">' in body
    assert '<div class="result-outcome">' in body
    assert '<div class="result-transcript">' in body
    assert body.index('class="result-outcome"') < body.index('class="result-transcript"')


def test_job_detail_without_transcript_keeps_divs_balanced(demo_config):
    """Identify/verify/process results carry outcome rows but no transcript.

    The transcript column's closing tag used to be emitted outside its
    `{% if transcript %}` guard, so every non-transcribe result shipped one
    stray `</div>` that popped the job card body open in the browser.
    """
    result = {
        "speakers": [
            {
                "identity": "alice",
                "similarity": 0.93,
                "metric": "cosine",
                "decision": "MATCH",
                "candidates": [{"speakerId": "alice", "similarity": 0.93}],
            }
        ],
    }
    with TestClient(create_app(demo_config)) as client:
        client.app.state.job_store.save(
            "rows-only",
            "-",
            "analyze",
            {"jobId": "rows-only", "kind": "analyze", "state": "completed", "result": result},
        )
        page = client.get("/ui/jobs?job=rows-only")

    assert page.status_code == 200
    body = page.text
    assert '<div class="result-outcome">' in body
    assert "result-transcript" not in body
    assert body.count("<div") == body.count("</div>")


def test_job_detail_transcript_only_result_keeps_one_column(demo_config):
    """A transcribe result has no outcome column, so the grid must not squeeze it."""
    result = {
        "transcript": {
            "language": "tr",
            "segments": [
                {"startSeconds": 0.0, "endSeconds": 1.2, "text": "merhaba", "confidence": 0.9}
            ],
        }
    }
    with TestClient(create_app(demo_config)) as client:
        client.app.state.job_store.save(
            "transcript-only",
            "-",
            "analyze",
            {"jobId": "transcript-only", "kind": "analyze", "state": "completed", "result": result},
        )
        page = client.get("/ui/jobs?job=transcript-only")

    assert page.status_code == 200
    assert '<div class="result-transcript">' in page.text
    assert 'class="result-outcome"' not in page.text


def test_ui_job_controls_reject_non_controllable_jobs(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        handle = app.state.job_manager.begin("analyze", 1, "running")
        for action in ("pause", "resume", "stop"):
            response = client.post(f"/ui/jobs/{handle.job_id}/{action}")
            assert response.status_code == 409
            assert "does not support controls" in response.text
        app.state.job_manager.finish()


def test_running_job_card_offers_the_current_file_for_playback(demo_config):
    """The progress card plays the recording under processing.

    The snapshot carries `currentAudioUrl` only when the running operation can
    serve the file, so the card must render a player for it and nothing dead
    otherwise. Asserted against a stored snapshot, matching the other
    template-behaviour tests.
    """
    with TestClient(create_app(demo_config)) as client:
        client.app.state.job_store.save(
            "playing-run",
            "-",
            "analyze",
            {
                "jobId": "playing-run",
                "kind": "analyze",
                "state": "running",
                "currentFile": "alice/one.wav",
                "currentAudioUrl": "/v1/data-sources/src1/audio?path=alice%2Fone.wav",
            },
        )
        page = client.get("/ui/jobs?job=playing-run")
        assert page.status_code == 200
        assert "/v1/data-sources/src1/audio?path=alice%2Fone.wav" in page.text
        assert "job-current-player" in page.text


def test_enrollment_result_rows_play_linked_references(
    monkeypatch, tmp_path, demo_config, tone_factory
):
    """A stored enrollment result plays its speakers' references from their files.

    Playback is resolved from the live catalog at render time (not frozen into
    the stored payload), so rows for speakers whose references still link to a
    registered source get the same listen control the duplicate report offers,
    and rows without a resolvable reference say so.
    """
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "enroll-dataset"
    (dataset / "alice").mkdir(parents=True)
    tone_factory("alice.wav", 300, duration=1.0).replace(dataset / "alice" / "call.wav")
    demo_config = updated(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Enroll", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        enrolled = client.post(
            f"/v1/data-sources/{added['id']}/enroll",
            json={"selection": "selected", "speakerIds": ["alice"]},
        )
        assert enrolled.status_code == 200, enrolled.text

        client.app.state.job_store.save(
            "enrolled-with-audio",
            "-",
            "enroll",
            {
                "jobId": "enrolled-with-audio",
                "kind": "enroll",
                "state": "completed",
                "result": {
                    "status": "COMPLETED",
                    "items": [
                        {
                            "speakerId": "alice",
                            "displayName": "Alice",
                            "status": "ENROLLED",
                            "fileCount": 1,
                            "speechDurationSeconds": 3.2,
                        },
                        {
                            "speakerId": "bob",
                            "displayName": "Bob",
                            "status": "ENROLLED",
                            "fileCount": 1,
                            "speechDurationSeconds": 2.0,
                        },
                    ],
                },
            },
        )
        page = client.get("/ui/jobs?job=enrolled-with-audio")
        assert page.status_code == 200
        body = page.text
        assert f"/v1/data-sources/{added['id']}/audio?path=alice%2Fcall.wav" in body
        assert "data-speaker-play" in body
        # bob has no reference that links to a registered file: stated, not offered.
        assert "bağlı kayıt yok" in body


def test_source_page_adds_and_renders_inventory_partial(demo_config, tmp_path):
    source_root = tmp_path / "recordings"
    (source_root / "alice").mkdir(parents=True)
    (source_root / "alice" / "sample.wav").write_bytes(b"not-decoded-audio")
    (tmp_path / "catalog.sqlite3").touch()

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/ui/sources",
            data={
                "name": "Demo recordings",
                "path": str(source_root),
                "source_type": "folder",
                "folder_layout": "flat",
            },
            follow_redirects=False,
        )
        assert added.status_code == 303
        assert added.headers["location"] == "/ui/sources?notice=added"

        page = client.get("/ui/sources")
        assert page.status_code == 200
        assert "Demo recordings" in page.text
        assert "Kayıtlı kaynaklar" in page.text
        assert "Veritabanlarını aç" in page.text
        assert str(demo_config.paths.enrollment.resolve()) not in page.text

        browser = client.get("/ui/partials/sources/browse?sourceType=folder")
        assert browser.status_code == 200
        assert "data-source-select" in browser.text
        database_browser = client.get(
            "/ui/partials/sources/browse",
            params={"sourceType": "database", "path": str(tmp_path)},
        )
        assert database_browser.status_code == 200
        assert 'data-source-select-type="database"' in database_browser.text

        source_id = client.get("/v1/data-sources").json()["sources"][0]["id"]
        inventory = client.get(f"/ui/partials/sources/{source_id}/inventory")
        toggled = client.post(f"/ui/sources/{source_id}/toggle", follow_redirects=False)
        deleted = client.post(f"/ui/sources/{source_id}/delete", follow_redirects=False)

    assert inventory.status_code == 200
    assert "alice" in inventory.text
    assert "1 dosya" in inventory.text
    assert toggled.status_code == 303
    assert deleted.status_code == 303


def test_source_edit_and_refresh_routes_update_registered_source(demo_config, tmp_path):
    source_root = tmp_path / "recordings"
    (source_root / "alice").mkdir(parents=True)
    (source_root / "alice" / "sample.wav").write_bytes(b"not-decoded-audio")
    moved_root = tmp_path / "renamed"
    (moved_root / "bob").mkdir(parents=True)
    (moved_root / "bob" / "clip.wav").write_bytes(b"not-decoded-audio")

    with TestClient(create_app(demo_config)) as client:
        client.post(
            "/ui/sources",
            data={
                "name": "Original",
                "path": str(source_root),
                "source_type": "folder",
                "folder_layout": "flat",
            },
            follow_redirects=False,
        )
        sources = client.get("/v1/data-sources").json()["sources"]
        source_id = next(
            item["id"] for item in sources if item.get("path") == str(source_root.resolve())
        )

        page = client.get("/ui/sources")
        assert f'id="source-row-{source_id}"' in page.text
        assert "Düzenle" in page.text
        assert f'value="{source_root}"' in page.text

        updated = client.post(
            f"/ui/sources/{source_id}/update",
            data={
                "name": "Renamed",
                "path": str(moved_root),
                "source_type": "folder",
                "folder_layout": "flat",
                "speaker_id_pattern": "",
            },
            follow_redirects=False,
        )
        assert updated.status_code == 303
        assert updated.headers["location"] == "/ui/sources?notice=updated"

        rejected = client.post(
            f"/ui/sources/{source_id}/update",
            headers={"HX-Request": "true"},
            data={
                "name": "Renamed",
                "path": str(tmp_path.parent / "outside-ui-source"),
                "source_type": "folder",
                "folder_layout": "flat",
                "speaker_id_pattern": "",
            },
        )
        assert rejected.status_code == 422
        assert 'id="source-list"' in rejected.text

        refreshed = client.post(f"/ui/sources/{source_id}/refresh", follow_redirects=False)
        assert refreshed.status_code == 303

        sources = client.get("/v1/data-sources").json()["sources"]
        source = next(item for item in sources if item["id"] == source_id)
        assert source["name"] == "Renamed"
        assert source["path"] == str(moved_root.resolve())


def test_source_browser_lists_files_and_shows_navigation(demo_config, tmp_path):
    root = tmp_path / "kayitlar"
    (root / "sub").mkdir(parents=True)
    (root / "notes.txt").write_text("x", encoding="utf-8")
    demo_config = updated(demo_config, api={"allowed_data_roots": [root]})

    with TestClient(create_app(demo_config)) as client:
        partial = client.get(
            "/ui/partials/sources/browse",
            params={"sourceType": "folder", "path": str(root)},
        )
        assert partial.status_code == 200
        # Every entry shows, including files of any extension and the editable path.
        assert "notes.txt" in partial.text
        assert "📄" in partial.text
        assert 'class="browser-path-form"' in partial.text
        assert f'value="{root}"' in partial.text

        nested = client.get(
            "/ui/partials/sources/browse",
            params={"sourceType": "folder", "path": str(root / "sub")},
        )
        assert nested.status_code == 200
        assert "Üst klasör" in nested.text
        assert "Veri kökleri" in nested.text

        outside = client.get(
            "/ui/partials/sources/browse",
            params={"sourceType": "folder", "path": str(tmp_path)},
        )
        assert outside.status_code == 422
        assert "Bu konum açılamadı" in outside.text


def test_source_add_rejects_path_outside_allowed_root(demo_config, tmp_path):
    outside = tmp_path.parent / "outside-ui-source"
    outside.mkdir(exist_ok=True)

    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/sources",
            data={"name": "Outside", "path": str(outside), "source_type": "folder"},
        )

    assert response.status_code == 422
    assert "izinli veri kökleri" in response.text


def test_source_add_returns_an_htmx_error_partial(demo_config):
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/sources",
            headers={"HX-Request": "true"},
            data={"name": "Invalid", "path": ".", "source_type": "unknown"},
        )

    assert response.status_code == 422
    assert 'id="source-list"' in response.text
    assert "folder veya database" in response.text


def test_source_registration_and_analysis_submit_durable_ui_jobs(demo_config, tmp_path):
    source_root = tmp_path / "recordings"
    speaker_root = source_root / "alice"
    speaker_root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate * 2, dtype=np.float32) / sample_rate
    tone = (0.25 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(speaker_root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "UI recordings", "path": str(source_root), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source_id = added.json()["source"]["id"]

        enroll_page = client.get(f"/ui/enroll?source={source_id}")
        analyze_page = client.get(f"/ui/analyze?source={source_id}")
        assert enroll_page.status_code == 200
        assert "Kaydı başlat" in enroll_page.text
        assert "alice" in enroll_page.text
        assert analyze_page.status_code == 200
        assert "alice/sample.wav" in analyze_page.text

        enrollment = client.post(
            "/ui/enroll",
            data={"source_id": source_id, "selection": "all"},
            follow_redirects=False,
        )
        assert enrollment.status_code == 303
        # Without JavaScript the run still redirects, but back to this page so the
        # result lands under the form that started it, the same way the analyze
        # step does.
        enroll_location = enrollment.headers["location"]
        assert enroll_location.startswith("/ui/enroll?")
        enroll_query = parse_qs(urlparse(enroll_location).query)
        assert enroll_query["source"] == [source_id]
        job_id = enroll_query["job"][0]

        enroll_page = client.get(enroll_location)
        assert 'id="enroll-job-region"' in enroll_page.text
        assert "İş sonucu" in enroll_page.text

        job_page = client.get(f"/ui/jobs?job={job_id}")
        assert job_page.status_code == 200
        assert "completed" in job_page.text
        assert "İş sonucu" in job_page.text
        assert 'hx-trigger="load delay:1s"' not in job_page.text
        # The summary under the progress bar counts the one audio file and the
        # one speaker the run created, instead of leaving the operator to read
        # the counts out of the raw JSON below.
        summary = re.search(r'<dl class="result-summary".*?</dl>', job_page.text, re.S)
        assert summary is not None
        assert "Aday kayıt" in summary.group(0)
        assert re.search(r"Aday kayıt</dt>\s*<dd>1</dd>", summary.group(0))
        assert re.search(r"yeni konuşmacı</dt>\s*<dd>1</dd>", summary.group(0))

        analysis = client.post(
            "/ui/analyze",
            data={
                "source_id": source_id,
                "relative_path": "alice/sample.wav",
                "operation": "process",
            },
            follow_redirects=False,
        )
        assert analysis.status_code == 303
        # Without JavaScript the run still redirects, but back to this page so
        # the result lands under the form the operator just used instead of
        # sending them to the jobs page.
        location = analysis.headers["location"]
        assert location.startswith("/ui/analyze?")
        redirected = parse_qs(urlparse(location).query)
        assert redirected["source"] == [source_id]
        assert redirected["operation"] == ["process"]
        job_id = redirected["job"][0]

        inline = client.get(location)
        assert inline.status_code == 200
        assert 'id="analysis-job-region"' in inline.text
        assert "waveform" in inline.text

        job_page = client.get(f"/ui/jobs?job={job_id}")
        assert job_page.status_code == 200
        assert "audioUrl" in job_page.text
        assert "waveform" in job_page.text
        # A single-file analysis reports speakers split by whether the catalog
        # recognised them, which is the question the operation actually answers.
        assert re.search(r"konuşmacı</dt>\s*<dd>\d+</dd>", job_page.text)
        assert re.search(r"eşleşti</dt>\s*<dd>\d+</dd>", job_page.text)
        assert re.search(r"bilinmiyor</dt>\s*<dd>\d+</dd>", job_page.text)

        export = client.get(f"/ui/jobs/{job_id}/export.csv")
        assert export.status_code == 200
        assert export.headers["content-type"].startswith("text/csv")
        assert "speaker" in export.text

        with client.stream("GET", f"/ui/jobs/{job_id}/events") as events:
            event_text = "".join(events.iter_text())
        assert "event: job" in event_text


def test_analysis_starts_in_place_under_htmx(demo_config, tmp_path):
    """A run started with HTMX swaps the result region instead of navigating.

    One operation is usually a step in a series on the same recording, so the
    form that started it must stay put with its file, operation and metric
    intact; only the result region is replaced.
    """
    source_root = tmp_path / "recordings"
    speaker_root = source_root / "alice"
    speaker_root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate * 2, dtype=np.float32) / sample_rate
    tone = (0.25 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(speaker_root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "UI recordings", "path": str(source_root), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source_id = added.json()["source"]["id"]

        page = client.get(f"/ui/analyze?source={source_id}")
        assert 'id="analysis-job-region"' in page.text
        assert 'hx-post="/ui/analyze"' in page.text
        assert 'hx-target="#analysis-job-region"' in page.text

        started = client.post(
            "/ui/analyze",
            headers={"HX-Request": "true"},
            data={
                "source_id": source_id,
                "relative_path": "alice/sample.wav",
                "operation": "process",
            },
            follow_redirects=False,
        )
        assert started.status_code == 200
        # The region root comes back on its own, so the form around it is never
        # re-rendered and keeps the operator's choices.
        assert started.text.strip().startswith('<div id="analysis-job-region"')
        assert "job-detail-" in started.text
        # Still queued, so the card is rendered streaming rather than terminal.
        assert "data-job-stream=" in started.text

        # A rejection swaps the same region at the failing status, so the error
        # is read next to the form that caused it.
        rejected = client.post(
            "/ui/analyze",
            headers={"HX-Request": "true"},
            data={
                "source_id": source_id,
                "relative_path": "alice/sample.wav",
                "operation": "verify",
            },
        )
        assert rejected.status_code == 422
        assert rejected.text.strip().startswith('<div id="analysis-job-region"')
        assert "konuşmacı seçmelisiniz" in rejected.text
        assert '<div class="notice error" role="alert">' in rejected.text


def test_enrollment_starts_in_place_under_htmx(demo_config, tmp_path):
    """A registration started with HTMX swaps the result region, not the page.

    Enrollment is one step of a series on the same source, so the form that
    started it must stay put with its scope and filters intact; only the result
    region is replaced, and the card then streams to its terminal result there.
    """
    source_root = tmp_path / "recordings"
    speaker_root = source_root / "alice"
    speaker_root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate * 2, dtype=np.float32) / sample_rate
    tone = (0.25 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(speaker_root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "UI recordings", "path": str(source_root), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source_id = added.json()["source"]["id"]

        page = client.get(f"/ui/enroll?source={source_id}")
        assert 'hx-post="/ui/enroll"' in page.text
        assert 'hx-target="#enroll-job-region"' in page.text
        assert 'id="enroll-job-region"' in page.text

        started = client.post(
            "/ui/enroll",
            headers={"HX-Request": "true"},
            data={"source_id": source_id, "selection": "all"},
        )
        assert started.status_code == 200
        # The region root comes back on its own, so the form around it is never
        # re-rendered and keeps the operator's choices.
        assert started.text.strip().startswith('<div id="enroll-job-region"')
        assert "job-detail-" in started.text
        assert "data-job-stream=" in started.text

        # A rejection swaps the same region at the failing status, so the error
        # is read next to the form that caused it.
        rejected = client.post(
            "/ui/enroll",
            headers={"HX-Request": "true"},
            data={"source_id": source_id, "selection": "selected"},
        )
        assert rejected.status_code == 422
        assert rejected.text.strip().startswith('<div id="enroll-job-region"')
        assert "En az bir konuşmacı seçin" in rejected.text
        assert '<div class="notice error" role="alert">' in rejected.text


def test_enroll_and_analyze_explain_a_source_that_is_not_usable(demo_config, tmp_path):
    source_root = tmp_path / "recordings"
    speaker_root = source_root / "alice"
    speaker_root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate, dtype=np.float32) / sample_rate
    tone = (0.25 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(speaker_root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Stale recordings", "path": str(source_root), "sourceType": "folder"},
        )
        source_id = added.json()["source"]["id"]

        # A usable source renders the working form with no warning.
        assert (
            "kaynağı şu anda kullanılamıyor"
            not in client.get(f"/ui/enroll?source={source_id}").text
        )

        # A disabled source is named in the warning on both operator pages.
        toggled = client.post(f"/ui/sources/{source_id}/toggle", follow_redirects=False)
        assert toggled.status_code == 303
        for page in (f"/ui/enroll?source={source_id}", f"/ui/analyze?source={source_id}"):
            response = client.get(page)
            assert response.status_code == 200
            assert "“Stale recordings” kaynağı şu anda kullanılamıyor" in response.text

        # A removed or unknown id falls back to the raw id, so a stale link still
        # tells the operator exactly which source is gone.
        removed = client.get("/ui/enroll?source=deleted-source-id")
        assert removed.status_code == 200
        assert "“deleted-source-id” kaynağı şu anda kullanılamıyor" in removed.text

        # The English catalogue is used when the locale cookie says so.
        client.cookies.set("sesatlas-lang", "en")
        english = client.get(f"/ui/analyze?source={source_id}")
        assert "“Stale recordings” cannot be used right now" in english.text


def test_mutations_reject_sources_that_cannot_run_them(demo_config, tmp_path):
    """The enroll run and the inventory fragment refuse unusable sources.

    A source the operator disabled, an unknown id from a stale form and a
    deleted source all fail fast on the mutation path — the run never starts
    and the fragment answers 404 — instead of failing partway through.
    """
    source_root = tmp_path / "unusable-recordings"
    speaker_root = source_root / "alice"
    speaker_root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate, dtype=np.float32) / sample_rate
    tone = (0.25 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(speaker_root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Disabled recordings", "path": str(source_root), "sourceType": "folder"},
        )
        source_id = added.json()["source"]["id"]
        toggled = client.post(f"/ui/sources/{source_id}/toggle", follow_redirects=False)
        assert toggled.status_code == 303

        # A disabled source cannot start a registration.
        disabled = client.post(
            "/ui/enroll",
            headers={"HX-Request": "true"},
            data={"source_id": source_id, "selection": "all"},
        )
        assert disabled.status_code == 422
        assert "Bu kaynak türünde kayıt başlatılamaz." in disabled.text

        # Neither can an unknown id a stale form still carries.
        unknown = client.post(
            "/ui/enroll",
            headers={"HX-Request": "true"},
            data={"source_id": "deleted-source-id", "selection": "all"},
        )
        assert unknown.status_code == 422
        assert "Bu kaynak türünde kayıt başlatılamaz." in unknown.text

        # The inventory fragment answers 404 for a source that is gone.
        missing = client.get("/ui/partials/sources/deleted-source-id/inventory")
        assert missing.status_code == 404
        assert "Data source was not found" in missing.text


def test_select_all_deselect_all_reach_every_selectable_list(demo_config, tmp_path):
    """Bulk selection tools are not a duplicate-report-only feature.

    The catalog's speaker table and the enroll page's speaker picker both
    offer rows of checkboxes, so both get the select-all/deselect-all pair.
    The buttons name their checkbox set with a selector because the catalog's
    boxes attach to their form with the form= attribute instead of nesting
    inside it.
    """
    source_root = tmp_path / "bulk-recordings"
    speaker_root = source_root / "alice"
    speaker_root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate, dtype=np.float32) / sample_rate
    tone = (0.25 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(speaker_root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Bulk recordings", "path": str(source_root), "sourceType": "folder"},
        )
        source_id = added.json()["source"]["id"]

        # The enroll picker carries the pair scoped to its own fieldset.
        enroll_page = client.get(f"/ui/enroll?source={source_id}")
        assert enroll_page.status_code == 200
        assert 'data-select-toggle="all"' in enroll_page.text
        assert 'data-select-toggle="none"' in enroll_page.text
        assert "data-select-scope=\"[data-scope='selected'] input[name='speaker_ids']\"" in (
            enroll_page.text
        )

        # Enroll so the catalog table has rows, then check the bulk toolbar.
        client.post(
            "/ui/enroll",
            data={"source_id": source_id, "selection": "all"},
            follow_redirects=False,
        )
        catalog_page = client.get("/ui/catalog")
        assert catalog_page.status_code == 200
        assert "data-select-scope=\"#catalog-speakers-region input[name='speaker_ids']\"" in (
            catalog_page.text
        )

        # The live-search swap returns the same toolbar, so a narrowed result
        # keeps the pair.
        narrowed = client.get("/ui/catalog?q=ali&speakersOnly=1")
        assert narrowed.status_code == 200
        assert 'data-select-toggle="all"' in narrowed.text

    # The shared binder exists and runs on load and after every HTMX swap,
    # matching the duplicate-report tooling it generalizes. The two listeners
    # used to be byte-identical copies, and the count pinned that duplication;
    # one bindAll bound to both events is the same guarantee stated once.
    from importlib.resources import files

    script = files("sa_app").joinpath("ui/static/app.js").read_text(encoding="utf-8")
    assert "const bindSelectToggles" in script
    assert "const bindAll" in script
    assert "bindSelectToggles();" in script
    assert script.count('addEventListener("DOMContentLoaded", bindAll)') == 1
    assert script.count('addEventListener("htmx:afterSwap", bindAll)') == 1


def test_failed_ui_analysis_is_recorded_as_a_terminal_job(demo_config, tmp_path):
    source_root = tmp_path / "broken-recordings"
    speaker_root = source_root / "alice"
    speaker_root.mkdir(parents=True)
    (speaker_root / "broken.wav").write_bytes(b"not-audio")

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Broken recordings", "path": str(source_root), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source_id = added.json()["source"]["id"]
        queued = client.post(
            "/ui/analyze",
            data={
                "source_id": source_id,
                "relative_path": "alice/broken.wav",
                "operation": "identify",
            },
            follow_redirects=False,
        )
        assert queued.status_code == 303
        job_id = parse_qs(urlparse(queued.headers["location"]).query)["job"][0]
        job_page = client.get(f"/ui/jobs?job={job_id}")
        partial = client.get(f"/ui/partials/jobs/{job_id}")

    assert job_page.status_code == 200
    assert "failed" in job_page.text
    assert 'hx-trigger="load delay:1s"' not in job_page.text
    assert partial.status_code == 200
    assert "failed" in partial.text
    assert "audioUrl" not in partial.text


def test_catalog_and_admin_views_render_and_manage_speaker(demo_config, tmp_path):
    source_root = tmp_path / "recordings"
    speaker_root = source_root / "alice"
    speaker_root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate * 2, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 180 * time)).astype(np.float32)
    sf.write(speaker_root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Catalog recordings", "path": str(source_root), "sourceType": "folder"},
        )
        source_id = added.json()["source"]["id"]
        enrollment = client.post(
            "/ui/enroll",
            data={"source_id": source_id, "selection": "all"},
            follow_redirects=False,
        )
        assert enrollment.status_code == 303

        catalog = client.get("/ui/catalog")
        assert catalog.status_code == 200
        assert "alice" in catalog.text
        assert "Bütünlük" in catalog.text

        renamed = client.post(
            "/ui/catalog/speakers/alice/rename",
            data={"display_name": "Alice Example"},
            follow_redirects=False,
        )
        assert renamed.status_code == 303
        tagged = client.post(
            "/ui/catalog/speakers/alice/tag",
            data={"speaker_type": "ROBOT"},
            follow_redirects=False,
        )
        assert tagged.status_code == 303
        catalog = client.get("/ui/catalog?q=Alice")
        assert "Alice Example" in catalog.text
        assert "ROBOT" in catalog.text

        deleted = client.post(
            "/ui/catalog/speakers/alice/delete",
            follow_redirects=False,
        )
        assert deleted.status_code == 303
        inactive = client.get("/ui/catalog?includeInactive=1")
        assert "Pasif" in inactive.text
        restored = client.post(
            "/ui/catalog/speakers/alice/restore",
            follow_redirects=False,
        )
        assert restored.status_code == 303

        # Erasure workflow: soft delete, review on the detail page, purge.
        deleted_again = client.post(
            "/ui/catalog/speakers/alice/delete",
            follow_redirects=False,
        )
        assert deleted_again.status_code == 303
        detail = client.get("/ui/speakers/alice")
        assert detail.status_code == 200
        assert "Kalıcı olarak sil" in detail.text
        purged = client.post(
            "/ui/catalog/speakers/alice/purge",
            follow_redirects=False,
        )
        assert purged.status_code == 303
        assert purged.headers["location"] == "/ui/catalog?notice=purged"
        noticed = client.get("/ui/catalog?notice=purged")
        assert "kalıcı olarak silindi" in noticed.text
        assert "Alice Example" not in noticed.text

        settings = client.get("/ui/admin/settings")
        system = client.get("/ui/admin/system")
        benchmarks = client.get("/ui/admin/benchmarks")
        assert settings.status_code == 200
        assert "Tüm yapılandırma" in settings.text
        assert system.status_code == 200
        assert "Sistem durumu" in system.text
        assert benchmarks.status_code == 200
        assert "Benchmark kayıtları" in benchmarks.text

        # The settings page edits the whole schema; submitting it unchanged is a
        # no-op apply of every key it rendered.
        whole_form = {
            field.path: ("1" if field.kind == "checkbox" and field.checked else field.value)
            for field in iter_advanced_fields(demo_config.model_dump(mode="json"))
            if field.kind != "checkbox" or field.checked
        }
        applied = client.post(
            "/ui/admin/settings",
            data={**whole_form, "action": "apply"},
            follow_redirects=False,
        )
        assert applied.status_code == 303


def _benchmark_report(**overrides) -> dict:
    report = {
        "model": "fake_deterministic",
        "files": 2,
        "top1Accuracy": 0.5,
        "knownRecall": 0.5,
        "unknownRejectionRate": 1.0,
        "falseIdentificationRate": 0.0,
        "processingErrors": 0,
        "knownRows": 2,
        "unknownRows": 0,
        "p50Ms": 10.0,
        "p95Ms": 20.0,
        "p99Ms": 30.0,
        "wallClockSeconds": 1.0,
        "rtf": 0.1,
        "filesPerSecond": 2.0,
        "audioSecondsPerSecond": 10.0,
        "decisionReasons": {"MATCH": 1},
        "similarityStats": {"min": 0.1, "mean": 0.5, "max": 0.9},
        "perSpeaker": [
            {
                "speakerId": "alice",
                "attempts": 2,
                "correct": 1,
                "unknownReturned": 0,
                "avgSimilarity": 0.5,
            }
        ],
        "thresholdBlocked": {"count": 1, "avgBestScore": 0.4},
        "topConfusions": [
            {"expected": "alice", "returned": "bob", "count": 1, "avgSimilarity": 0.5}
        ],
        "failedFiles": [],
        "catalog": {
            "modelKey": "fake_deterministic",
            "enrolledSpeakers": ["alice"],
            "coverage": {"expectedCount": 1, "enrolledOverlap": 1, "missingFromCatalog": []},
        },
    }
    report.update(overrides)
    return report


def test_benchmark_history_lists_scores_and_opens_detail_page(demo_config, tmp_path):
    """The benchmark page lists finished runs with their scores, and each run
    opens a detail page showing the settings and results it was produced with."""
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        f"path,speaker_id,is_known\n{tmp_path / 'a.wav'},alice,true\n",
        encoding="utf-8",
    )
    record = save_benchmark_run(_benchmark_report(), demo_config, manifest)
    run_id = record["id"]

    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/admin/benchmarks")
        assert page.status_code == 200
        assert run_id in page.text
        assert "fake_deterministic" in page.text
        assert "50.0%" in page.text
        assert f'href="/ui/admin/benchmarks/{run_id}"' in page.text

        detail = client.get(f"/ui/admin/benchmarks/{run_id}")
        assert detail.status_code == 200
        assert "Sonuç skorları" in detail.text
        assert "Koşum ayarları" in detail.text
        assert "Bu koşunun tam yapılandırması" in detail.text
        assert "alice" in detail.text

        missing = client.get("/ui/admin/benchmarks/20990101T000000000000Z-deadbeef")
        assert missing.status_code == 404


def test_benchmark_detail_lists_each_scale_of_a_scaling_run(demo_config, tmp_path):
    """A scaling record holds one report per scale; the detail page shows every
    scale's own scores instead of a single headline."""
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        f"path,speaker_id,is_known\n{tmp_path / 'a.wav'},alice,true\n",
        encoding="utf-8",
    )
    report = {
        "model": "fake_deterministic",
        "scales": [
            _benchmark_report(files=1, top1Accuracy=1.0),
            _benchmark_report(files=2, top1Accuracy=0.25),
        ],
    }
    record = save_benchmark_run(report, demo_config, manifest, kind="scaling", scales=[1, 2])
    run_id = record["id"]

    with TestClient(create_app(demo_config)) as client:
        detail = client.get(f"/ui/admin/benchmarks/{run_id}")
        assert detail.status_code == 200
        assert "Ölçek (dosya)" in detail.text
        assert "100.0%" in detail.text
        assert "25.0%" in detail.text


def test_admin_runtime_settings_swaps_region_without_full_reload(demo_config, tmp_path):
    """An HTMX apply swaps the settings region with the notice and the live values.

    The settings form is the whole schema, so the swap asserts the promoted-tier
    key an administrator changed and the changed-key count in the notice."""
    whole_form = {
        field.path: field.value
        for field in iter_advanced_fields(demo_config.model_dump(mode="json"))
        if field.kind != "checkbox"
    }
    ticked = {
        field.path: "1"
        for field in iter_advanced_fields(demo_config.model_dump(mode="json"))
        if field.kind == "checkbox" and field.checked
    }
    with TestClient(create_app(demo_config)) as client:
        applied = client.post(
            "/ui/admin/settings",
            data={
                **whole_form,
                **ticked,
                "action": "apply",
                "api.thread_budget": "3",
            },
            headers={"HX-Request": "true"},
        )
        assert applied.status_code == 200
        assert 'id="admin-settings-region"' in applied.text
        assert translate("notice.advanced_applied", "tr", changed=1) in applied.text
        assert 'name="api.thread_budget" type="number" step="1"' in applied.text
        assert 'value="3"' in applied.text

        # A rejected apply echoes the typed values back instead of reverting them.
        rejected = client.post(
            "/ui/admin/settings",
            data={**whole_form, **ticked, "action": "apply", "search.top_k": "0"},
            headers={"HX-Request": "true"},
        )
        assert rejected.status_code == 422
        assert 'id="admin-settings-region"' in rejected.text
        assert 'id="search-top_k" name="search.top_k" type="number" step="1" min="1" value="0"' in (
            rejected.text
        )


def test_transcript_utterances_group_adjacent_segments():
    """Adjacent segments merge into one utterance; a long silence starts a new one."""
    from sa_app.api.routers.ui import _utterances

    segments = [
        {"startSeconds": 0.0, "endSeconds": 0.4, "text": "Merhaba"},
        {"startSeconds": 0.45, "endSeconds": 0.9, "text": "nasılsınız"},
        {"startSeconds": 4.0, "endSeconds": 4.5, "text": "İyiyim teşekkürler"},
    ]
    grouped = _utterances(segments)
    assert [item["text"] for item in grouped] == [
        "Merhaba nasılsınız",
        "İyiyim teşekkürler",
    ]
    assert grouped[0]["start"] == 0.0
    assert grouped[0]["end"] == 0.9
    assert grouped[1]["start"] == 4.0

    # Malformed and empty input is dropped rather than rendered.
    assert _utterances([None, {"text": ""}, {"text": "x", "startSeconds": "a"}]) == []
    assert _utterances("not-a-list") == []


def test_timestamp_filter_formats_media_positions():
    from sa_app.api.routers.ui import _timestamp

    assert _timestamp(0) == "0:00"
    assert _timestamp(9.6) == "0:09"
    assert _timestamp(75) == "1:15"
    assert _timestamp(3671) == "1:01:11"
    assert _timestamp(None) == "0:00"


def test_the_result_gauge_shows_the_threshold_that_judged_the_score() -> None:
    """A raw similarity is unreadable without the bar it was compared against.

    Under the default hybrid metric the threshold is 0.82 while the documented
    headline is 0.7, so a 0.84 match clears the bar by 0.02. Rendering the
    metric without the threshold leaves the operator unable to tell a clear
    match from a marginal one.
    """
    from jinja2 import Environment

    from sa_app.api.routers.ui import _similarity_pct
    from sa_app.ui.i18n import translator

    source = (
        '<div class="identity-gauge">'
        "{% if top.get('metric') %}<span>{{ top.get('metric') }}</span>{% endif %}"
        "{% if top.get('threshold') is not none %}"
        "<span>{{ t('result.gauge.threshold') }} {{ top.get('threshold') | round(4) }}</span>"
        "{% endif %}</div>"
    )
    env = Environment()
    env.filters["similarity_pct"] = _similarity_pct
    template = env.from_string(source)

    rendered = template.render(
        top={"similarity": 0.84, "metric": "hybrid", "threshold": 0.82},
        t=translator("en"),
    )
    assert "hybrid" in rendered
    assert "threshold 0.82" in rendered

    # No decision ran (identification disabled), so no bar is claimed.
    assert "threshold" not in template.render(
        top={"similarity": None, "metric": "hybrid", "threshold": None},
        t=translator("en"),
    )


def test_duration_filter_follows_the_page_locale():
    """Duration suffixes are presentation text, so they are localised.

    The filter is context-aware: it reads the `t` translator from the render
    context and falls back to Turkish units when none is supplied. An English
    page must not show a Turkish `sn`/`dk`/`sa` suffix.
    """
    from jinja2 import Environment

    from sa_app.api.routers.ui import _duration
    from sa_app.ui.i18n import translator

    env = Environment()
    env.filters["duration"] = _duration
    template = env.from_string("{{ seconds | duration }}")

    assert template.render(seconds=45, t=translator("tr")) == "45 sn"
    assert template.render(seconds=45, t=translator("en")) == "45 s"
    assert template.render(seconds=305, t=translator("tr")) == "5 dk 5 sn"
    assert template.render(seconds=305, t=translator("en")) == "5 min 5 s"
    assert template.render(seconds=7385, t=translator("tr")) == "2 sa 3 dk"
    assert template.render(seconds=7385, t=translator("en")) == "2 h 3 min"
    # Junk still degrades to the em dash, and no translator still gives Turkish.
    assert template.render(seconds=None, t=translator("en")) == "0 s"
    assert template.render(seconds="junk", t=translator("en")) == "—"
    assert template.render(seconds=45) == "45 sn"


def test_score_chart_stays_hidden_until_it_is_painted():
    """The chart box must not render as an empty bordered placeholder.

    The template marks it hidden and `app.js` only reveals it after Chart.js has
    produced a canvas, so a result with no candidate scores — or a blocked CDN —
    falls back to the match table instead of a blank box.
    """
    from importlib.resources import files

    template = (
        files("sa_app")
        .joinpath("ui/templates/partials/job_detail.html")
        .read_text(encoding="utf-8")
    )
    assert "data-analysis-chart hidden" in template

    script = files("sa_app").joinpath("ui/static/app.js").read_text(encoding="utf-8")
    assert "element.hidden = false;" in script
    # The chart dataset label is localised through the catalogue, not hard-coded.
    assert 'label: t("result.col.similarity")' in script
    assert '"Benzerlik"' not in script


def test_transcript_jump_binder_does_not_claim_the_match_play_buttons():
    """`bindTranscriptJumps` must not take the merge-list play buttons.

    Every binder in `app.js` shares one `dataset.bound` marker, so the first
    binder to see an element owns it and the rest skip it. `initMedia()` (which
    calls the transcript binder) runs before `bindMatchPlayers()`, and the match
    and candidate play buttons carry a `data-seek` because they seek to a
    recorded speech range. With the old bare `[data-seek]` selector the
    transcript binder won, and its handler needs a `[data-result]` audio
    ancestor — a control the merge list does not have — so clicking a play
    button in the duplicate report did nothing at all.
    """
    from importlib.resources import files

    script = files("sa_app").joinpath("ui/static/app.js").read_text(encoding="utf-8")
    body = script.split("const bindTranscriptJumps = () => {", 1)[1].split("\n  };", 1)[0]

    assert "button[data-seek]:not([data-speaker-play]):not([data-candidate-play])" in body, (
        "the transcript-jump selector must exclude the match play buttons; otherwise it "
        "claims them through the shared dataset.bound marker and the merge-list player "
        "never gets bound"
    )
    # The dropdown options carry a seek value as well, so the element type is part
    # of the scope: an <option> is never a transcript control.
    assert "button[data-seek]" in body


def test_emotion_windows_normalize_both_payload_shapes():
    """Windows flatten out of tracks; empty-speech windows carry no sentiment."""
    from sa_app.api.routers.ui import _emotion_overall, _emotion_windows

    emotion = {
        "tracks": [
            {
                "speakerLabel": "SPEAKER_00",
                "summary": {
                    "dominantEmotion": "neutral",
                    "dominantSentiment": "negative",
                    "dominantEmotionScore": 0.62,
                },
                "windows": [
                    {
                        "startSeconds": 0.0,
                        "endSeconds": 2.0,
                        "summary": {
                            "dominantEmotion": "calm",
                            "dominantSentiment": "positive",
                            "dominantEmotionScore": 0.8,
                        },
                    },
                    # No speech in this window: no summary, so nothing to show.
                    {"startSeconds": 2.0, "endSeconds": 4.0, "summary": None},
                ],
            }
        ]
    }
    windows = _emotion_windows(emotion)
    assert len(windows) == 1
    assert windows[0]["start"] == 0.0
    assert windows[0]["end"] == 2.0
    assert windows[0]["sentiment"] == "positive"
    assert windows[0]["emotion"] == "calm"

    overall = _emotion_overall(emotion)
    assert overall is not None
    assert overall["sentiment"] == "negative"
    assert overall["emotion"] == "neutral"

    # Defensive shapes must not raise.
    assert _emotion_windows(None) == []
    assert _emotion_windows({"tracks": "no"}) == []
    backwards = {"tracks": [{"windows": [{"startSeconds": 2, "endSeconds": 1, "summary": {}}]}]}
    assert _emotion_windows(backwards) == []
    assert _emotion_overall({"tracks": []}) is None


def test_similarity_pct_clamps_into_a_gauge_sweep():
    """Similarity may be negative or absent; the arc length must stay sane."""
    from sa_app.api.routers.ui import _similarity_pct

    assert _similarity_pct(1.0) == 100.0
    assert _similarity_pct(0.0) == 50.0
    assert _similarity_pct(-1.0) == 0.0
    # Out-of-range and junk values clamp rather than produce a broken gradient.
    assert _similarity_pct(4.2) == 100.0
    assert _similarity_pct(-9) == 0.0
    assert _similarity_pct(None) == 0.0
    assert _similarity_pct("abc") == 0.0


def test_speaker_results_accepts_every_operation_envelope():
    """identify returns results[], process returns speakers[], candidates stand alone."""
    from sa_app.api.routers.ui import _speaker_results

    identify = {"results": [{"metric": "cosine", "similarity": 0.9}]}
    assert _speaker_results(identify) == identify["results"]

    process = {"speakers": [{"speakerLabel": "SPEAKER_00", "similarity": 0.8}]}
    assert _speaker_results(process) == process["speakers"]

    bare = {"candidates": [{"speakerId": "alice", "similarity": 0.7}]}
    assert _speaker_results(bare) == [{"candidates": bare["candidates"]}]

    # Junk and empty payloads must not raise.
    assert _speaker_results(None) == []
    assert _speaker_results({}) == []
    assert _speaker_results({"results": "no"}) == []
    assert _speaker_results({"results": [None, "x", {"ok": True}]}) == [{"ok": True}]


def test_running_job_card_is_streamed_and_offers_a_no_js_refresh():
    """The job partial is wired to the SSE stream, not a 1s poll.

    Asserted against the packaged template: with the deterministic fake
    providers a job finishes before the redirect can be followed, so a rendered
    running card cannot be produced reliably in a unit test. The runtime
    behaviour is covered by the Playwright SSE and polling-fallback tests.
    """
    from importlib.resources import files

    template = (
        files("sa_app")
        .joinpath("ui/templates/partials/job_detail.html")
        .read_text(encoding="utf-8")
    )
    assert "data-job-stream=\"{{ job.get('jobId', '') }}\"" in template
    assert "delay:1s" not in template
    # The no-JavaScript path for progress must survive losing the poll.
    assert "t('job.refresh')" in template


def test_busy_message_is_turkish_and_names_the_slot_holder(demo_config):
    """The refusal is operator copy, in Turkish, and names what holds the slot."""
    from starlette.requests import Request

    from sa_app.api.routers.ui import _busy_message

    app = create_app(demo_config)
    app.state.job_manager.begin(kind="enroll", total=3, current="alice/two.wav", phase="enroll")
    try:
        request = Request(
            {
                "type": "http",
                "app": app,
                "headers": [],
                "method": "GET",
                "path": "/ui/analyze",
                "query_string": b"",
                "server": ("test", 80),
                "scheme": "http",
                "root_path": "",
            }
        )
        message = _busy_message(request)
        assert "yazıcı slotu" in message
        assert "toplu kayıt" in message
        assert "alice/two.wav" in message
        assert "yeniden deneyin" in message
        # The machine-facing JobBusyError string stays English and must not leak here.
        assert "already running" not in message
    finally:
        app.state.job_manager.finish()


def test_speaker_results_reads_every_operation_envelope():
    """The result card renders the identity gauge and match table for any shape.

    `verify` is the sneaky one: it returns a flat envelope with no list wrapper,
    so it must fold into a single row. Without it the ACCEPT/REJECT decision is
    only visible inside the collapsed raw-JSON details.
    """
    from sa_app.api.routers.ui import _speaker_results

    verify = {
        "speakerId": "alice",
        "decision": "ACCEPT",
        "similarity": 0.93,
        "threshold": 0.7,
        "metric": "cosine",
        "scoreComponents": {"cosine": 0.93},
    }
    rows = _speaker_results(verify)
    assert len(rows) == 1
    assert rows[0]["identity"] == "alice"
    assert rows[0]["similarity"] == 0.93
    assert rows[0]["decision"] == "ACCEPT"

    # identify (results[]), process (speakers[]) and bare candidates all work.
    assert _speaker_results({"results": [{"identity": "a"}, {"identity": "b"}]}) == [
        {"identity": "a"},
        {"identity": "b"},
    ]
    assert _speaker_results({"speakers": [{"identity": "a"}]}) == [{"identity": "a"}]
    assert _speaker_results({"candidates": [{"speakerId": "a"}]}) == [
        {"candidates": [{"speakerId": "a"}]}
    ]

    # Non-shapes stay empty so the card renders no stray rows.
    assert _speaker_results({}) == []
    assert _speaker_results(None) == []
    assert _speaker_results([]) == []


def test_result_summary_reads_enrollment_and_analysis_envelopes():
    """The summary line counts both envelopes and hides everything else.

    Enrollment and single-file analysis answer different questions, so they get
    different counters; a shape with no aggregate would otherwise print a zero
    that reads like an outcome.
    """
    from sa_app.api.routers.ui import _result_summary

    enrolled = _result_summary(
        {
            "source": "/tmp/recordings",
            "status": "PARTIAL",
            "totalSpeakers": 3,
            "enrolledCount": 2,
            "failedCount": 1,
            "items": [],
            "totalFiles": 11,
            "newCount": 1,
            "existingCount": 1,
        }
    )
    assert enrolled == [
        {"label": "result.summary.files", "value": 11},
        {"label": "result.summary.new_speakers", "value": 1},
        {"label": "result.summary.updated_speakers", "value": 1},
        {"label": "result.summary.skipped", "value": 1},
    ]

    # An analysis split: detected speakers, then matched vs unknown identities.
    analysed = _result_summary(
        {
            "file": "alice/a.wav",
            "speakers": [{"identity": "alice"}, {"identity": None}],
        }
    )
    assert analysed == [
        {"label": "result.summary.speakers", "value": 2},
        {"label": "result.summary.matched", "value": 1},
        {"label": "result.summary.unknown", "value": 1},
    ]

    # Shapes with nothing to count stay empty so the block is not rendered.
    assert _result_summary({"speakerId": "alice", "decision": "ACCEPT"}) == []
    assert _result_summary({"speakers": []}) == []
    assert _result_summary({"transcript": "..."}) == []
    assert _result_summary(None) == []


def test_enroll_record_filter_quick_set_saves_previews_and_resets(
    demo_config, tmp_path, tone_factory
):
    source_root = tmp_path / "recordings"
    speaker = source_root / "alice"
    speaker.mkdir(parents=True)
    tone_factory("sample.wav", 220.0, duration=2.0).replace(speaker / "sample.wav")

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "UI recordings", "path": str(source_root), "sourceType": "folder"},
        )
        source_id = added.json()["source"]["id"]

        page = client.get(f"/ui/enroll?source={source_id}")
        assert page.status_code == 200
        assert "Kayıt filtreleri" in page.text
        assert 'name="min_duration"' in page.text
        assert 'hx-post="/ui/partials/enroll/filter-preview"' in page.text

        saved = client.post(
            "/ui/enroll/filters",
            data={
                "source_id": source_id,
                "min_duration": "3.0",
                "min_size_mib": "",
                "max_duration": "",
                "over_policy": "",
                "crop_origin": "tail",
                "crop_seconds": "4.0",
            },
            follow_redirects=False,
        )
        assert saved.status_code == 303
        assert saved.headers["location"] == (f"/ui/enroll?source={source_id}&notice=filters_saved")

        stored = next(
            item
            for item in client.get("/v1/data-sources").json()["sources"]
            if item["id"] == source_id
        )
        assert stored["recordFilters"] == {
            "minDurationSeconds": 3.0,
            "minSizeBytes": None,
            "maxDurationSeconds": None,
            "overDurationPolicy": None,
            "cropOrigin": "tail",
            "cropSeconds": 4.0,
        }

        prefilled = client.get(f"/ui/enroll?source={source_id}")
        assert 'name="min_duration"' in prefilled.text and 'value="3.0"' in prefilled.text

        preview = client.post(
            "/ui/partials/enroll/filter-preview",
            data={"source_id": source_id, "min_duration": "3.0"},
            headers={"HX-Request": "true"},
        )
        assert preview.status_code == 200
        assert "Beklenen etki" in preview.text

        invalid = client.post(
            "/ui/enroll/filters",
            data={"source_id": source_id, "min_duration": "abc"},
            follow_redirects=False,
        )
        assert invalid.status_code == 422
        assert "geçerli sayısal değer" in invalid.text

        reset = client.post(
            "/ui/enroll/filters",
            data={"source_id": source_id, "reset": "1"},
            follow_redirects=False,
        )
        assert reset.status_code == 303
        assert f"/ui/enroll?source={source_id}&notice=filters_reset" == reset.headers["location"]
        stored = next(
            item
            for item in client.get("/v1/data-sources").json()["sources"]
            if item["id"] == source_id
        )
        assert stored["recordFilters"] is None


def test_enroll_filter_quick_set_is_not_offered_for_database_sources(demo_config, tmp_path):
    import sqlite3

    database = tmp_path / "records.db"
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE enrollment_profiles (id TEXT PRIMARY KEY, speaker_id TEXT)")
    connection.commit()
    connection.close()

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "DB", "path": str(database), "sourceType": "database"},
        )
        assert added.status_code == 200
        source_id = added.json()["source"]["id"]

        page = client.get(f"/ui/enroll?source={source_id}")

        assert page.status_code == 200
        assert "Kayıt filtreleri" not in page.text
        assert "/ui/enroll/filters" not in page.text


def test_enroll_filter_quick_set_swaps_region_without_full_reload(
    demo_config, tmp_path, tone_factory
):
    """An HTMX save/reset swaps only the filter region and keeps the outcome notice."""
    source_root = tmp_path / "source"
    speaker = source_root / "alice"
    speaker.mkdir(parents=True)
    tone_factory("sample.wav", 220.0, duration=2.0).replace(speaker / "sample.wav")

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "UI recordings", "path": str(source_root), "sourceType": "folder"},
        )
        source_id = added.json()["source"]["id"]

        saved = client.post(
            "/ui/enroll/filters",
            data={"source_id": source_id, "min_duration": "3.0", "crop_origin": "tail"},
            headers={"HX-Request": "true"},
        )
        assert saved.status_code == 200
        # The partial is the region root, not a whole page.
        assert 'id="enroll-filters-region"' in saved.text
        assert "Kayıt filtreleri kaydedildi" in saved.text
        assert 'value="3.0"' in saved.text

        stored = next(
            item
            for item in client.get("/v1/data-sources").json()["sources"]
            if item["id"] == source_id
        )
        assert stored["recordFilters"]["minDurationSeconds"] == 3.0

        invalid = client.post(
            "/ui/enroll/filters",
            data={"source_id": source_id, "min_duration": "abc"},
            headers={"HX-Request": "true"},
        )
        assert invalid.status_code == 422
        assert 'id="enroll-filters-region"' in invalid.text
        assert "geçerli sayısal değer" in invalid.text

        reset = client.post(
            "/ui/enroll/filters",
            data={"source_id": source_id, "reset": "1"},
            headers={"HX-Request": "true"},
        )
        assert reset.status_code == 200
        assert 'id="enroll-filters-region"' in reset.text
        assert "Kaynak genel ses ayarını izliyor" in reset.text
        stored = next(
            item
            for item in client.get("/v1/data-sources").json()["sources"]
            if item["id"] == source_id
        )
        assert stored["recordFilters"] is None


def test_catalog_references_distinguish_same_named_recordings(demo_config):
    """Two recordings with the same file name must not render as duplicate rows.

    The reference table shows the bare source name, so references from
    different recordings that happen to share a file name are told apart by
    their recording id, which the payload already carries.
    """
    with TestClient(create_app(demo_config)) as client:
        with client.app.state.service_state.lease() as runtime:
            # One bare reference (the pre-recording-id era) and two that share a
            # file name across different recordings.
            for source_name, recording_id in (
                ("eskimiş.wav", None),
                ("kayıt.wav", "544111"),
                ("kayıt.wav", "544222"),
            ):
                runtime.repository.add_reference(
                    "ALICE",
                    "Alice",
                    runtime.embedder.model_key,
                    np.ones(4, dtype=np.float32),
                    audio_sha256=f"{source_name}-{recording_id}-hash",
                    source_name=source_name,
                    recording_id=recording_id,
                    channel_index=0,
                    speech_duration_seconds=1.0,
                    vad_activity_ratio=1.0,
                    clipping_ratio=0.0,
                    quality_score=1.0,
                )
        page = client.get("/ui/catalog", params={"speaker": "ALICE"}).text

    # The bare reference keeps its plain row; the two same-named references each
    # name the recording they came from, so the rows cannot be mistaken for
    assert "eskimiş.wav <small" not in page
    assert 'kayıt.wav <small class="muted">(544111)</small>' in page
    assert 'kayıt.wav <small class="muted">(544222)</small>' in page


def test_speaker_label_display():
    from sa_app.api.routers.ui import _speaker_label_display

    context_tr = {"t": lambda key: "Konuşmacı" if key == "result.col.speaker" else ""}
    assert _speaker_label_display(context_tr, "SPEAKER_00") == "Konuşmacı 1 (SPEAKER_00)"
    assert _speaker_label_display(context_tr, "SPEAKER_02") == "Konuşmacı 3 (SPEAKER_02)"
    assert _speaker_label_display(context_tr, "Alice") == "Alice"
    assert _speaker_label_display(context_tr, None) == "—"


def test_match_result_table_renders_play_buttons_for_both_sides(
    monkeypatch, tmp_path, demo_config, tone_factory
):
    from starlette.testclient import TestClient

    from sa_app.api.app import create_app

    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "match-dataset"
    (dataset / "alice").mkdir(parents=True)
    tone_factory("alice.wav", 300, duration=1.0).replace(dataset / "alice" / "call.wav")
    demo_config = updated(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )

    app = create_app(demo_config)
    with TestClient(app) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Match", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        enrolled = client.post(
            f"/v1/data-sources/{added['id']}/enroll",
            json={"selection": "selected", "speakerIds": ["alice"]},
        )
        assert enrolled.status_code == 200, enrolled.text

        client.app.state.job_store.save(
            "test-match-job",
            "-",
            "analyze",
            {
                "jobId": "test-match-job",
                "kind": "analyze",
                "state": "completed",
                "currentFile": "recording1.wav",
                "result": {
                    "audioUrl": "/v1/data-sources/ds1/audio?path=recording1.wav",
                    "speakers": [
                        {
                            "speakerLabel": "SPEAKER_00",
                            "identity": "alice",
                            "decision": "MATCH",
                            "similarity": 0.85,
                            "speechDurationSeconds": 4.5,
                            "metric": "cosine",
                            "segments": [
                                {
                                    "startSeconds": 1.2,
                                    "endSeconds": 4.5,
                                    "speakerLabel": "SPEAKER_00",
                                }
                            ],
                            "candidates": [
                                {
                                    "speakerId": "alice",
                                    "displayName": "Alice",
                                    "similarity": 0.85,
                                }
                            ],
                        }
                    ],
                },
            },
        )
        page = client.get("/ui/jobs?job=test-match-job")
        assert page.status_code == 200
        body = page.text
        assert "data-speaker-play" in body
        assert 'data-seek="1.2"' in body
        assert 'data-end="4.5"' in body
        assert "data-candidate-play" in body
        assert f"/v1/data-sources/{added['id']}/audio?path=alice%2Fcall.wav" in body


def test_ui_strings_single_occurrence_on_full_page_and_present_on_htmx(demo_config):
    from starlette.testclient import TestClient

    from sa_app.api.app import create_app

    app = create_app(demo_config)
    with TestClient(app) as client:
        client.app.state.job_store.save(
            "job-strings-test",
            "-",
            "analyze",
            {"jobId": "job-strings-test", "state": "completed"},
        )
        # Full page load: base.html renders ui-strings once; partial must not duplicate it
        full_page = client.get("/ui/jobs?job=job-strings-test")
        assert full_page.status_code == 200
        assert full_page.text.count('id="ui-strings"') == 1

        # HTMX partial load: partial renders ui-strings for progressive enhancement
        partial = client.get("/ui/partials/jobs/job-strings-test", headers={"HX-Request": "true"})
        assert partial.status_code == 200
        assert partial.text.count('id="ui-strings"') == 1


def test_destructive_forms_render_confirm_guards(demo_config):
    import numpy as np
    from starlette.testclient import TestClient

    from sa_app.api.app import create_app

    app = create_app(demo_config)
    with TestClient(app) as client:
        with client.app.state.service_state.lease() as runtime:
            runtime.repository.add_reference(
                "alice",
                "Alice Example",
                runtime.embedder.model_key,
                np.ones(4, dtype=np.float32),
                audio_sha256="sample-hash",
                source_name="sample.wav",
                recording_id=None,
                channel_index=0,
                speech_duration_seconds=1.5,
                vad_activity_ratio=1.0,
                clipping_ratio=0.0,
                quality_score=1.0,
            )

        # Catalog page includes confirm guards on row delete and bulk delete
        catalog_page = client.get("/ui/catalog")
        assert catalog_page.status_code == 200
        assert 'onsubmit="return confirm(' in catalog_page.text
        assert 'onclick="return confirm(' in catalog_page.text

        # Speaker detail page includes confirm guards on reference delete
        detail_page = client.get("/ui/speakers/alice")
        assert detail_page.status_code == 200
        assert 'onsubmit="return confirm(' in detail_page.text
