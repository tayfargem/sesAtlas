"""Playwright smoke tests for the server-rendered operator UI.

The real FastAPI app is served over an in-process uvicorn server. These tests
cover the new path-based shell, source workflow, legacy redirects, and the
specialist pages that remain available during the migration. They skip cleanly
when Playwright or its Chromium binary is unavailable.
"""

import json
import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient

from sa_app.api.app import create_app
from sa_app.ui.i18n import translate

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import sync_playwright  # noqa: E402

from sa_app.config.assembly import overlay_config


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _serve(config: Any, configure: Any = None) -> Iterator[str]:
    app = create_app(config)
    if configure is not None:
        configure(app)
    port = _free_port()
    uconfig = uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="warning", access_log=False
    )
    server = uvicorn.Server(uconfig)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline:
            server.should_exit = True
            raise RuntimeError("uvicorn did not start in time")
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture
def live_server(demo_config) -> Iterator[str]:
    yield from _serve(demo_config)


class _StubSTTEngine:
    """Deterministic STT stand-in so the transcript view can be exercised in a browser.

    Segments deliberately straddle the 0.6s utterance gap so the grouping rule
    is exercised: the first two merge, the third starts a new utterance.
    """

    def transcribe(self, audio, *, return_timestamps: bool = True) -> Any:
        from sa_stt import STTResult, TranscriptSegment

        return STTResult(
            text="Merhaba nasılsınız. İyiyim teşekkürler.",
            segments=[
                TranscriptSegment(0.0, 0.4, "Merhaba"),
                TranscriptSegment(0.45, 0.9, "nasılsınız"),
                TranscriptSegment(1.7, 2.4, "İyiyim teşekkürler."),
            ],
            processing_time_seconds=0.01,
            model_name="stub-tr",
        )


@pytest.fixture
def live_server_with_stt(demo_config, tmp_path) -> Iterator[str]:
    """A server whose transcription service returns a deterministic stub result."""
    from sa_stt import TranscriptionService

    demo_config = overlay_config(demo_config, stt={"enabled": True})

    def configure(app: Any) -> None:
        app.state.service_state.get().transcription = TranscriptionService(
            _StubSTTEngine(), tmp_path / "transcripts"
        )

    yield from _serve(demo_config, configure)


@pytest.fixture
def live_server_emotion(demo_config) -> Iterator[str]:
    """A server with the deterministic fake emotion provider enabled."""
    demo_config = overlay_config(demo_config, emotion={"enabled": True, "provider": "fake"})
    yield from _serve(demo_config)


@pytest.fixture
def live_server_duplicates(monkeypatch, tmp_path, demo_config, tone_factory) -> Iterator[str]:
    """A server whose catalog holds two near-identical speakers, so the merge
    list offers a playable reference on both sides of a match."""
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "duplicates-dataset"
    for speaker_id in ("A", "B"):
        (dataset / speaker_id).mkdir(parents=True)
        tone_factory(f"{speaker_id}.wav", 300, duration=1.0).replace(
            dataset / speaker_id / "call.wav"
        )
    demo_config = overlay_config(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )

    # Enroll against the same configuration the server will serve, so the
    # catalog it renders is the one seeded here.
    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Duplicates", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        for speaker_id in ("A", "B"):
            enrolled = client.post(
                f"/v1/data-sources/{added['id']}/enroll",
                json={"selection": "selected", "speakerIds": [speaker_id]},
            )
            assert enrolled.status_code == 200, enrolled.text

    yield from _serve(demo_config)


def test_new_workspace_is_responsive_and_navigation_works(live_server: str) -> None:
    """The Jinja shell is usable at phone width and uses path-based navigation."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        context = browser.new_context(viewport={"width": 390, "height": 844})
        page = context.new_page()
        try:
            page.goto(live_server + "/ui/workspace", wait_until="load")
            page.wait_for_selector("h1")
            # Compared against the catalogue so a copy edit does not fail here.
            assert page.title() == f"SesAtlas · {translate('shell.nav.workspace', 'tr')}"
            assert page.locator("a[href='/ui/sources']").count() >= 1
            assert page.locator("#libtab-register").count() == 0
            assert page.evaluate(
                "() => document.documentElement.scrollWidth <= window.innerWidth + 1"
            )
            assert (
                page.locator(".workflow").evaluate(
                    "(node) => getComputedStyle(node).gridTemplateColumns.split(' ').length"
                )
                == 1
            )

            for width in (768, 1280):
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(live_server + "/ui/workspace", wait_until="load")
                assert page.evaluate(
                    "() => document.documentElement.scrollWidth <= window.innerWidth + 1"
                )
            page.set_viewport_size({"width": 390, "height": 844})

            page.locator("a[href='/ui/sources']").first.click()
            page.wait_for_url("**/ui/sources")
            assert page.locator("h1").inner_text() == "Veri kaynakları"
            assert page.locator("form[action='/ui/sources']").count() == 1

            page.locator("a[href='/ui/enroll']").first.click()
            page.wait_for_url("**/ui/enroll")
            assert page.locator("h1").inner_text() == "Konuşmacı kaydı"
        finally:
            context.close()
            browser.close()


def test_the_merge_list_play_button_plays_the_referenced_recording(
    live_server_duplicates: str,
) -> None:
    """Clicking a duplicate-row play button must actually start playback.

    Every binder in `app.js` shares one `dataset.bound` marker, so the first
    binder to see an element owns it. The match play buttons carry a `data-seek`
    like the transcript controls do, and the transcript binder ran first, so the
    button was left with a handler that needs a `[data-result]` audio ancestor
    the merge list does not have: the control rendered, its URL served audio,
    and clicking it did nothing. Only a browser can catch that, which is why
    this sits next to the server-side tests rather than replacing them.
    """
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(
                args=["--autoplay-policy=no-user-gesture-required"]
            )
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            page.goto(live_server_duplicates + "/ui/catalog?duplicates=1", wait_until="load")
            page.wait_for_selector("[data-speaker-play]")
            assert page.locator("[data-speaker-play]").count() >= 2, (
                "both sides of a match must offer a player"
            )
            button = page.locator("[data-speaker-play]").first
            button.click()
            # The playing state is set before playback resolves, so it is the
            # signal that the button's own handler ran at all.
            page.wait_for_selector("[data-speaker-play].is-playing", timeout=5000)
            # Clicking again is the stop toggle.
            button.click()
            page.wait_for_function(
                "() => !document.querySelector('[data-speaker-play].is-playing')", timeout=5000
            )
        finally:
            page.close()
            browser.close()


def test_side_panel_rows_share_one_left_edge(live_server: str) -> None:
    """Every panel row starts at the same left edge, icon and label included.

    Pico ships generic `nav ul` rules that centre the items and hang links
    outside the list with negative margins. When the app.css reset regresses,
    each row shrinks to its own label and the icons stop lining up.
    """
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        try:
            page.goto(live_server + "/ui/workspace", wait_until="load")
            page.wait_for_selector(".side-nav a")
            geometry = page.evaluate(
                "() => [...document.querySelectorAll('.side-nav a')].map((row) => ({"
                " row: Math.round(row.getBoundingClientRect().x),"
                " icon: Math.round(row.querySelector('svg').getBoundingClientRect().x),"
                " label: Math.round(row.querySelector('span').getBoundingClientRect().x)"
                "}))"
            )
            assert geometry, "the shell has no panel rows"
            for edge in ("row", "icon", "label"):
                xs = {entry[edge] for entry in geometry}
                assert len(xs) == 1, f"panel {edge} edges drift across rows: {geometry}"
        finally:
            context.close()
            browser.close()


def test_source_workflow_adds_source_and_loads_inventory(
    live_server: str, tone_factory, tmp_path
) -> None:
    """A source can be added through the server route and inspected progressively."""
    source_root = tmp_path / "browser-source"
    (source_root / "alice").mkdir(parents=True)
    database_file = tmp_path / "catalog.sqlite3"
    database_file.touch()
    tone_factory("browser-source/alice/one.wav", 300)
    tone_factory("browser-source/alice/two.wav", 420)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            response = page.request.post(
                f"{live_server}/ui/sources",
                form={
                    "name": "Browser source",
                    "path": str(source_root),
                    "source_type": "folder",
                    "folder_layout": "flat",
                },
            )
            assert response.ok, response.text()
            page.goto(live_server + "/ui/sources", wait_until="load")
            assert page.get_by_role("link", name="Veritabanlarını aç").count() == 1
            page.get_by_role("link", name="Klasörleri aç").click()
            page.wait_for_selector("#source-browser .browser-entry")
            page.get_by_role("button", name="Bu klasörü seç").first.click()
            assert page.locator("#source-form input[name='path']").input_value() == str(tmp_path)
            page.locator("#browser-path").fill(str(source_root))
            page.get_by_role("button", name="Git").click()
            page.wait_for_selector("#source-browser .browser-entry")
            assert page.locator("#browser-path").input_value() == str(source_root)
            page.get_by_role("link", name="alice").click()
            page.wait_for_function(
                "document.querySelector('#browser-path').value.endsWith('alice')"
            )
            assert "one.wav" in page.inner_text("#source-browser")
            page.get_by_role("link", name="Veritabanlarını aç").click()
            page.wait_for_selector("#source-browser .browser-entry")
            page.locator("#source-browser a").first.click()
            page.wait_for_selector("#source-browser button[data-source-select-type='database']")
            page.locator(f"#source-browser button[data-source-select='{database_file}']").click()
            assert page.locator("#source-form input[name='path']").input_value() == str(
                database_file
            )
            assert page.locator("#source-type").input_value() == "database"
            assert "Browser source" in page.inner_text("#source-list")
            page.get_by_role("link", name="Envanteri göster").first.click()
            page.wait_for_selector(".inventory-list")
            assert "alice" in page.inner_text(".inventory-list")
            assert "2 dosya" in page.inner_text(".inventory-list")
            page.locator("summary:has-text('Düzenle')").first.click()
            page.locator(".source-edit-form input[name='name']").fill("Renamed source")
            page.locator(".source-edit-form button[type='submit']").click()
            page.wait_for_selector("text=Renamed source")
        finally:
            browser.close()


def test_htmx_source_errors_render_in_place(live_server: str, tmp_path) -> None:
    """HTMX validation errors stay in the source list without a full reload."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            page.goto(live_server + "/ui/sources", wait_until="load")
            page.evaluate("window.__uiMarker = 'kept'")
            page.locator("#source-form input[name='name']").fill("Outside")
            page.locator("#source-form input[name='path']").fill(
                str(tmp_path.parent / "outside-ui-source")
            )
            page.locator("#source-form button[type='submit']").click()
            page.wait_for_selector("#source-list .notice.error")
            assert "outside api.allowed_data_roots" in page.inner_text("#source-list")
            assert page.evaluate("window.__uiMarker") == "kept"
        finally:
            browser.close()


def test_operator_registration_and_analysis_workflow(
    live_server: str, tone_factory, tmp_path
) -> None:
    """The primary source → registration → analysis flow works in a browser."""
    source_root = tmp_path / "browser-workflow"
    (source_root / "alice").mkdir(parents=True)
    tone_factory("browser-workflow/alice/one.wav", 330)
    tone_factory("browser-workflow/alice/two.wav", 440)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            response = page.request.post(
                f"{live_server}/v1/data-sources",
                data=json.dumps(
                    {
                        "name": "Browser workflow",
                        "path": str(source_root),
                        "sourceType": "folder",
                        "folderLayout": "flat",
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            assert response.ok, response.text()
            source_id = response.json()["source"]["id"]

            page.goto(f"{live_server}/ui/enroll?source={source_id}", wait_until="load")
            page.locator("input[name='selection'][value='all']").check()
            page.get_by_role("button", name="Kaydı başlat").click()
            _wait_for_job_in_place(page)
            assert page.url.endswith(f"/ui/enroll?source={source_id}"), (
                "the registration navigated away from the page that started it"
            )

            page.goto(f"{live_server}/ui/analyze?source={source_id}", wait_until="load")
            audio = page.locator("audio.audio-preview")
            assert "one.wav" in (audio.get_attribute("src") or "")
            page.locator("#analysis-file").select_option("alice/two.wav")
            page.wait_for_function(
                "() => document.querySelector('audio.audio-preview')?.src.includes('two.wav')"
            )
            page.locator('label[for="op-process"]').click()
            page.get_by_role("button", name="Analizi başlat").click()
            _wait_for_job_in_place(page)
            # The run stayed on this page, so the file preview and the result's
            # replay are both on screen; both are native elements.
            assert page.locator("audio.audio-preview").count() == 2
        finally:
            browser.close()


def test_process_result_draws_speaker_regions_on_the_waveform(
    live_server: str, tone_factory, tmp_path
) -> None:
    """A `process` result paints one labelled region per segment from the payload.

    Also pins the no-JS/no-plugin contract: the native audio element and the result
    table are rendered server-side, so the page is complete without the plugin.
    """
    source_root = tmp_path / "regions"
    (source_root / "alice").mkdir(parents=True)
    tone_factory("regions/alice/one.wav", 330, duration=1.0)
    tone_factory("regions/alice/two.wav", 440, duration=1.0)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            created = page.request.post(
                f"{live_server}/v1/data-sources",
                data=json.dumps(
                    {
                        "name": "Regions",
                        "path": str(source_root),
                        "sourceType": "folder",
                        "folderLayout": "flat",
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            assert created.ok, created.text()
            source_id = created.json()["source"]["id"]

            page.goto(f"{live_server}/ui/analyze?source={source_id}", wait_until="load")
            page.locator("#analysis-file").select_option("alice/two.wav")
            page.locator('label[for="op-process"]').click()
            page.get_by_role("button", name="Analizi başlat").click()
            _wait_for_job_in_place(page)

            # Server-rendered fallbacks exist regardless of the enhancement. The run
            # stayed on this page, so the file preview and the result's replay are
            # both on screen; both are native elements.
            assert page.locator("#analysis-job-region audio.audio-preview").count() == 1
            assert page.locator("audio.audio-preview").count() == 2
            assert page.locator(".result-table table").count() == 1
            expected = page.evaluate(
                "() => {const p=JSON.parse(document.querySelector"
                "('script.analysis-result').textContent);"
                "return (p.speakers||[]).reduce((n,s)=>n+(s.segments||[]).length,0);}"
            )
            assert expected > 0, "payload carried no speaker segments to draw"

            # The timeline depends only on the payload and the native audio, so it
            # renders with no optional library loaded at all.
            page.wait_for_selector(".speaker-timeline:not([hidden]) .speaker-segment")
            drawn = page.locator(".speaker-segment").count()
            assert drawn == expected, f"expected {expected} segments, drew {drawn}"
            first = page.locator(".speaker-segment").first
            assert first.inner_text().strip(), "segment must carry a text label"
            assert first.get_attribute("title"), "segment must carry its time range"
            # Segments are laid out as percentages of the audio duration and stay
            # inside it; the first one may legitimately start at 0.
            geometry = page.evaluate(
                "() => [...document.querySelectorAll('.speaker-segment')].map(n => {"
                "const l=parseFloat(n.style.left), w=parseFloat(n.style.width);"
                "return {l, r:l+w};})"
            )
            for item in geometry:
                assert 0 <= item["l"] < 100, f"segment starts outside the track: {item}"
                assert item["r"] <= 100.01, f"segment overflows the track: {item}"
                assert item["r"] > item["l"], f"segment has no width: {item}"
        finally:
            browser.close()


def test_speaker_timeline_survives_missing_optional_libraries(
    live_server: str, tone_factory, tmp_path
) -> None:
    """The speaker timeline and result tables need no optional library.

    `docs/interface/ui-standard.md` rule 3 requires optional libraries to fail silently rather
    than break the page, so this blocks wavesurfer and Chart.js and asserts the
    native audio, the server-rendered tables and the speaker timeline still work.
    HTMX stays available: it is a page dependency, not an optional enhancement,
    and `obey_UI.md` §6 already records it as CDN-loaded.
    """
    source_root = tmp_path / "offline"
    (source_root / "alice").mkdir(parents=True)
    tone_factory("offline/alice/one.wav", 330, duration=1.0)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            # Block only the optional enhancement bundles.
            page.route(
                "**cdn.jsdelivr.net/npm/wavesurfer.js**",
                lambda route: route.abort(),
            )
            page.route(
                "**cdn.jsdelivr.net/npm/chart.js**",
                lambda route: route.abort(),
            )
            created = page.request.post(
                f"{live_server}/v1/data-sources",
                data=json.dumps(
                    {
                        "name": "Offline",
                        "path": str(source_root),
                        "sourceType": "folder",
                        "folderLayout": "flat",
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            assert created.ok, created.text()
            source_id = created.json()["source"]["id"]

            page.goto(f"{live_server}/ui/analyze?source={source_id}", wait_until="load")
            page.locator("#analysis-file").select_option("alice/one.wav")
            page.locator('label[for="op-process"]').click()
            page.get_by_role("button", name="Analizi başlat").click()
            _wait_for_job_in_place(page)
            page.wait_for_selector(".speaker-timeline:not([hidden]) .speaker-segment")
            # Native fallbacks are all still present and usable. The run stayed on
            # this page, so the file preview is on screen alongside the result's
            # own player.
            assert page.locator("audio.audio-preview").count() == 2
            assert page.locator(".result-table table").count() == 1
            assert page.locator(".speaker-segment").count() >= 1
            # The optional waveform may hide itself; that must not break anything.
            assert page.locator(".job-detail").count() == 1
        finally:
            browser.close()


def test_transcript_renders_utterances_and_seeks_on_click(
    live_server_with_stt: str, tone_factory, tmp_path
) -> None:
    """Transcribed segments render as utterances and clicking one seeks the audio."""
    source_root = tmp_path / "stt-ui"
    (source_root / "alice").mkdir(parents=True)
    tone_factory("stt-ui/alice/one.wav", 330, duration=3.0)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            created = page.request.post(
                f"{live_server_with_stt}/v1/data-sources",
                data=json.dumps(
                    {
                        "name": "STT UI",
                        "path": str(source_root),
                        "sourceType": "folder",
                        "folderLayout": "flat",
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            assert created.ok, created.text()
            source_id = created.json()["source"]["id"]

            page.goto(f"{live_server_with_stt}/ui/analyze?source={source_id}", wait_until="load")
            page.locator("#analysis-file").select_option("alice/one.wav")
            page.locator('label[for="op-transcribe"]').click()
            page.get_by_role("button", name="Analizi başlat").click()
            _wait_for_job_in_place(page)

            # The first two segments merge; the third starts a new utterance.
            jumps = page.locator(".transcript-jump")
            assert jumps.count() == 2, "expected two grouped utterances"
            assert "Merhaba nasılsınız" in jumps.nth(0).inner_text()
            assert "0:00" in jumps.nth(0).inner_text()
            assert "İyiyim" in jumps.nth(1).inner_text()
            # Each control is a real button, so it is keyboard reachable.
            assert jumps.nth(0).evaluate("n => n.tagName") == "BUTTON"

            # Clicking the second utterance moves the player to its start time.
            # Scoped to the result region: the run stayed on this page, so the
            # form's file preview is also an `audio.audio-preview` and comes first.
            jumps.nth(1).click()
            page.wait_for_function(
                "() => {const a=document.querySelector('#analysis-job-region audio');"
                "return a && Math.abs(a.currentTime - 1.7) < 0.05;}"
            )
        finally:
            browser.close()


def test_emotion_result_renders_sentiment_strip_and_window_list(
    live_server_emotion: str, tone_factory, tmp_path
) -> None:
    """An emotion result shows a sentiment strip plus a readable window list."""
    source_root = tmp_path / "emotion-ui"
    (source_root / "alice").mkdir(parents=True)
    tone_factory("emotion-ui/alice/one.wav", 330, duration=6.0)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            created = page.request.post(
                f"{live_server_emotion}/v1/data-sources",
                data=json.dumps(
                    {
                        "name": "Emotion UI",
                        "path": str(source_root),
                        "sourceType": "folder",
                        "folderLayout": "flat",
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            assert created.ok, created.text()
            source_id = created.json()["source"]["id"]

            page.goto(f"{live_server_emotion}/ui/analyze?source={source_id}", wait_until="load")
            page.locator("#analysis-file").select_option("alice/one.wav")
            page.locator('label[for="op-emotion"]').click()
            page.get_by_role("button", name="Analizi başlat").click()
            _wait_for_job_in_place(page)

            expected = page.evaluate(
                "() => {const p=JSON.parse(document.querySelector"
                "('script.analysis-result').textContent);"
                "const e=p.emotion||p;"
                "return (e.tracks||[]).reduce((n,t)=>n+(t.windows||[])"
                ".filter(w=>w.summary).length,0);}"
            )
            assert expected > 0, "payload carried no emotion windows to show"

            # The server-rendered list is the accessible fallback and needs no JS.
            listed = page.locator(".emotion-line").count()
            assert listed == expected, f"expected {expected} lines, rendered {listed}"
            assert page.locator(".emotion-chip").count() >= 1

            # The strip is the visual summary and needs no optional library.
            page.wait_for_selector(".sentiment-strip:not([hidden]) .sentiment-window")
            drawn = page.locator(".sentiment-window").count()
            assert drawn == expected, f"expected {expected} windows, drew {drawn}"
            assert page.locator(".sentiment-window").first.get_attribute("title")
        finally:
            browser.close()


def test_identity_gauge_is_server_rendered_without_javascript(
    live_server: str, tone_factory, tmp_path
) -> None:
    """The identity gauge renders from the server with no optional library.

    Also pins the accessibility contract: the arc is decorative and the score,
    identity and decision are real text, so the headline survives with every CDN
    blocked and every script disabled.
    """
    source_root = tmp_path / "gauge"
    (source_root / "alice").mkdir(parents=True)
    tone_factory("gauge/alice/one.wav", 330, duration=3.0)
    tone_factory("gauge/alice/two.wav", 440, duration=3.0)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        context = browser.new_context(java_script_enabled=False)
        page = context.new_page()
        try:
            created = page.request.post(
                f"{live_server}/v1/data-sources",
                data=json.dumps(
                    {
                        "name": "Gauge",
                        "path": str(source_root),
                        "sourceType": "folder",
                        "folderLayout": "flat",
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            assert created.ok, created.text()
            source_id = created.json()["source"]["id"]

            # Register a speaker so an identity decision can be produced.
            # With JavaScript off there is no HTMX polling, so the submit falls
            # back to a redirect back to this page; there is no live card to
            # wait on, so the test refreshes like a no-JS operator would.
            page.goto(f"{live_server}/ui/enroll?source={source_id}", wait_until="load")
            page.locator("input[name='selection'][value='all']").check()
            page.get_by_role("button", name="Kaydı başlat").click()
            page.wait_for_url(f"**/ui/enroll?source={source_id}&job=*")
            _reload_until_job_completes(page)
            # Identify needs someone to match against, so prove the enrolment stuck.
            registered = page.request.get(f"{live_server}/v1/speakers").json()
            assert registered.get("speakers"), "enrolment registered no speaker"

            page.goto(f"{live_server}/ui/analyze?source={source_id}", wait_until="load")
            page.locator("#analysis-file").select_option("alice/two.wav")
            page.locator('label[for="op-identify"]').click()
            page.get_by_role("button", name="Analizi başlat").click()
            page.wait_for_url("**/ui/analyze?*job=*")
            _reload_until_job_completes(page)

            gauge = page.locator(".identity-gauge")
            assert gauge.count() == 1
            # The decorative arc is hidden from assistive tech.
            assert page.locator(".gauge").get_attribute("aria-hidden") == "true"
            sweep = page.locator(".gauge").get_attribute("style")
            assert "--gauge-pct" in sweep
            # The readable headline is plain text, not a canvas.
            assert page.locator(".identity-name").inner_text().strip()
            assert page.locator(".identity-score strong").inner_text().strip()
            assert page.locator(".identity-decision").inner_text().strip()
        finally:
            context.close()
            browser.close()


def _reload_until_job_completes(page: Any, attempts: int = 20) -> None:
    """Reload the page until the job card in place reports a terminal state.

    Used by the JavaScript-disabled test: with no HTMX there is no live polling,
    so the operator (and this helper) refresh to see the finished result.
    """
    for _ in range(attempts):
        state = page.locator(".job-detail .status")
        if state.count() and state.first.inner_text().strip() in {
            "completed",
            "failed",
            "cancelled",
        }:
            return
        page.reload(wait_until="load")
        time.sleep(0.25)
    raise AssertionError("job did not reach a terminal state")


def _wait_for_job_in_place(page: Any) -> None:
    """Wait for the run's card to finish where it was started.

    A run no longer navigates to /ui/jobs: the card is swapped into the page's own
    result region and streams itself there, so there is no URL to wait for. The
    form around it must still be there afterwards, which is the point of the swap.
    """
    page.wait_for_selector("#enroll-job-region .job-detail, #analysis-job-region .job-detail")
    page.wait_for_function(
        "() => document.querySelector('.job-detail .status')?.textContent.trim() === 'completed'"
    )
    assert page.locator("form[hx-post='/ui/analyze'], form[hx-post='/ui/enroll']").count() == 1, (
        "the form that started the run was replaced instead of the result region"
    )


def test_job_progress_uses_sse_and_renders_the_final_card(
    live_server: str, tone_factory, tmp_path
) -> None:
    """Progress arrives over SSE and the server re-renders the terminal card.

    Asserts the stream is really used (a request to /events) and that the polling
    fallback did not silently take over, so a broken SSE path cannot pass this.
    """
    source_root = tmp_path / "sse"
    (source_root / "alice").mkdir(parents=True)
    tone_factory("sse/alice/one.wav", 330, duration=1.0)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        events: list[str] = []

        def note_event(request: Any) -> None:
            if "/ui/jobs/" in request.url and request.url.endswith("/events"):
                events.append(request.url)

        page.on("request", note_event)
        try:
            created = page.request.post(
                f"{live_server}/v1/data-sources",
                data=json.dumps(
                    {
                        "name": "SSE",
                        "path": str(source_root),
                        "sourceType": "folder",
                        "folderLayout": "flat",
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            assert created.ok, created.text()
            source_id = created.json()["source"]["id"]

            page.goto(f"{live_server}/ui/analyze?source={source_id}", wait_until="load")
            page.locator("#analysis-file").select_option("alice/one.wav")
            page.locator('label[for="op-process"]').click()
            with page.expect_response(
                lambda r: r.request.method == "POST" and r.url.endswith("/ui/analyze")
            ) as queued:
                page.get_by_role("button", name="Analizi başlat").click()

            # Asserted on the swapped-in markup rather than the live DOM: this job
            # finishes in milliseconds, so the streaming card can be replaced before
            # a browser assertion observes it. What matters is what was swapped in.
            card_html = queued.value.text()
            assert "data-job-stream=" in card_html, "the queued card is not stream-wired"
            # Streamed, not polled on a timer.
            assert "load delay:1s" not in card_html

            page.wait_for_function(
                "() => document.querySelector('.job-detail .status')"
                "?.textContent.trim() === 'completed'",
                timeout=60000,
            )
            assert events, "no SSE request was made for the running job"
            # The terminal card is server-rendered, so the result table is present.
            assert page.locator(".result-table table").count() == 1
            # The finished card carries no stream hook any more.
            assert page.locator("[data-job-stream]").count() == 0
        finally:
            browser.close()


def test_job_progress_falls_back_to_polling_when_sse_is_unavailable(
    live_server: str, tone_factory, tmp_path
) -> None:
    """If the event stream cannot be opened, HTMX polling takes over.

    Guards the obey_UI rule 3 posture for real-time updates: a missing push
    channel must degrade to the old behaviour, not to a frozen card.
    """
    source_root = tmp_path / "nofallback"
    (source_root / "alice").mkdir(parents=True)
    tone_factory("nofallback/alice/one.wav", 330, duration=1.0)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            page.route("**/ui/jobs/*/events", lambda route: route.abort())
            created = page.request.post(
                f"{live_server}/v1/data-sources",
                data=json.dumps(
                    {
                        "name": "No SSE",
                        "path": str(source_root),
                        "sourceType": "folder",
                        "folderLayout": "flat",
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            assert created.ok, created.text()
            source_id = created.json()["source"]["id"]

            page.goto(f"{live_server}/ui/analyze?source={source_id}", wait_until="load")
            page.locator("#analysis-file").select_option("alice/one.wav")
            page.locator('label[for="op-process"]').click()
            page.get_by_role("button", name="Analizi başlat").click()

            # The stream is blocked, so the card must still reach its terminal
            # state through the polling fallback.
            page.wait_for_function(
                "() => document.querySelector('.job-detail .status')"
                "?.textContent.trim() === 'completed'",
                timeout=60000,
            )
            assert page.locator(".result-table table").count() == 1
        finally:
            browser.close()


def test_job_progress_polling_fallback_keeps_updating_a_slow_job(
    live_server: str, tone_factory, tmp_path, monkeypatch
) -> None:
    """A dropped stream polls for the whole run, not once.

    The fallback used to arm ``load delay:1s``, a trigger htmx fires only for
    nodes it has never initialized. The card swapped in by the first poll is
    initialized by that very swap, so no further poll ever fired and a run
    longer than one poll froze the card at its last state until the operator
    reloaded. A slow enrollment (several poll cycles) pins the interval
    fallback: the card must advance in place and reach its terminal state
    without any reload.
    """
    import sa_app.api.workflows as workflows_module

    real_enroll_batch = workflows_module.enroll_batch

    def slow_enroll_batch(service, entries, source, progress_cb=None, **kwargs):
        def slow_progress(done, total, current):
            if progress_cb is not None:
                progress_cb(done, total, current)
            time.sleep(0.8)

        return real_enroll_batch(service, entries, source, progress_cb=slow_progress, **kwargs)

    monkeypatch.setattr(workflows_module, "enroll_batch", slow_enroll_batch)

    source_root = tmp_path / "slowpoll"
    for name in ("ada", "bob", "cyd", "dan"):
        (source_root / name).mkdir(parents=True)
        tone_factory(f"slowpoll/{name}/one.wav", 330, duration=1.0)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            page.route("**/ui/jobs/*/events", lambda route: route.abort())
            created = page.request.post(
                f"{live_server}/v1/data-sources",
                data=json.dumps(
                    {
                        "name": "Slow poll",
                        "path": str(source_root),
                        "sourceType": "folder",
                        "folderLayout": "flat",
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            assert created.ok, created.text()
            source_id = created.json()["source"]["id"]

            page.goto(f"{live_server}/ui/enroll?source={source_id}", wait_until="load")
            page.get_by_role("button", name="Kaydı başlat").click()

            # Sample the progress line until the card reports a terminal state;
            # the run spans several poll cycles, so the polling fallback has to
            # keep re-rendering the card for this loop to end at all.
            progress_states: set[str] = set()
            deadline = time.time() + 60
            while time.time() < deadline:
                status = page.locator(".job-detail .status").first.inner_text(timeout=2000).strip()
                if status in {"completed", "failed", "cancelled"}:
                    break
                muted = page.locator(".job-detail-body > p.muted").first
                progress_states.add(muted.inner_text(timeout=2000).strip())
                time.sleep(0.3)
            else:
                raise AssertionError("the slow job never reached a terminal state in place")

            assert status == "completed", status
            assert len(progress_states) >= 2, (
                f"the card did not advance between polls: {sorted(progress_states)}"
            )
        finally:
            browser.close()


def test_second_writer_job_is_refused_with_a_message_naming_the_holder(live_server: str) -> None:
    """The writer slot refuses a second benchmark and says what is holding it.

    One catalog writer (a benchmark or an enrollment) runs at a time; a second
    one is rejected, not queued. The operator must be told plainly, in Turkish,
    what occupies the slot. One-shot analysis jobs are no longer refused here —
    they run alongside the writer (multi-job scheduling).
    """
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            form = {"dataset_path": "__builtin_smoke__"}
            # The first benchmark occupies the writer slot (the job begins
            # while the request is handled, before the response is sent).
            first = page.request.post(
                f"{live_server}/ui/admin/benchmarks/run", form=form, max_redirects=0
            )
            assert first.status in (200, 303), first.text()
            # A second benchmark while the first runs must be a clear 409 with
            # a Turkish explanation, or a fresh run if the slot freed up first.
            second = None
            for _ in range(50):
                second = page.request.post(
                    f"{live_server}/ui/admin/benchmarks/run", form=form, max_redirects=0
                )
                if second.status in (303, 409):
                    break
                time.sleep(0.1)
            assert second is not None
            if second.status == 409:
                assert "yazıcı slotu" in second.text()
                assert "yeniden deneyin" in second.text()
                # Machine-facing error text stays English on the API contract.
                assert "already running" not in second.text()
            else:
                pytest.skip("the benchmark finished before a second job could be refused")
        finally:
            browser.close()


def test_theme_toggle_persists_and_respects_an_explicit_choice(live_server: str) -> None:
    """The toggle persists, and an explicit choice beats the OS preference."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        context = browser.new_context(color_scheme="light")
        page = context.new_page()
        try:
            page.goto(live_server + "/ui/workspace", wait_until="load")
            toggle = page.locator("#theme-toggle")
            assert toggle.count() == 1
            # OS is light and nothing is stored, so the page starts light.
            page.wait_for_function("() => document.documentElement.dataset.theme === 'light'")
            assert toggle.get_attribute("aria-pressed") == "false"

            toggle.click()
            page.wait_for_function("() => document.documentElement.dataset.theme === 'dark'")
            assert toggle.get_attribute("aria-pressed") == "true"
            # The label names the action the button will perform next.
            assert "Açık" in (toggle.get_attribute("aria-label") or "")

            # The choice survives a reload even though the OS still says light.
            page.reload(wait_until="load")
            page.wait_for_function("() => document.documentElement.dataset.theme === 'dark'")
            assert page.locator("#theme-toggle").get_attribute("aria-pressed") == "true"

            # An explicit choice is not overridden by a later OS change.
            page.emulate_media(color_scheme="dark")
            page.wait_for_timeout(300)
            assert page.evaluate("document.documentElement.dataset.theme") == "dark"
        finally:
            context.close()
            browser.close()


def test_a_stored_light_choice_does_not_flash_dark_first(
    live_server: str, tone_factory, tmp_path
) -> None:
    """A reload paints the stored theme, not the OS one, before the first frame.

    The old build set ``data-theme`` from deferred ``app.js``, so between parse and
    script the attribute was unset and the dark media query won: on an OS set to
    dark with a stored light choice the page went dark and then corrected itself.
    The observer below reads the attribute at ``DOMContentLoaded``, which is before
    deferred scripts run, so it catches exactly that window.
    """
    source_root = tmp_path / "flash"
    (source_root / "alice").mkdir(parents=True)
    tone_factory("flash/alice/one.wav", 330, duration=1.0)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        try:
            setup = browser.new_context(color_scheme="dark")
            seeder = setup.new_page()
            seeder.goto(live_server + "/ui/workspace", wait_until="load")
            # An operator on a dark desktop who has chosen the light theme.
            seeder.evaluate("() => localStorage.setItem('sesatlas-theme', 'light')")

            # The gap this watches is between parsing finishing and the deferred
            # app.js running, which is exactly when the browser can paint. Polling
            # catches it: documentElement may not exist at document_start, so each
            # sample checks rather than assumes.
            watch = """
            () => {
              window.__themeSeen = [];
              const sample = () => {
                const el = document.documentElement;
                if (el) window.__themeSeen.push(el.dataset.theme || '(unset)');
              };
              const timer = setInterval(sample, 0);
              document.addEventListener('DOMContentLoaded', () => {
                sample();
                clearInterval(timer);
              });
            }
            """
            for path in ("/ui/catalog", "/ui/workspace"):
                page = setup.new_page()
                page.add_init_script(f"({watch.strip()})();")
                page.goto(live_server + path, wait_until="load")
                seen = page.evaluate("() => window.__themeSeen")
                assert seen, "the theme was never observable"
                wrong = [value for value in seen if value != "light"]
                assert not wrong, (
                    f"{path} exposed {wrong[0]!r} while light was stored; the theme"
                    " must be set inline before the first paint"
                )
                assert page.evaluate("() => document.documentElement.dataset.theme") == "light"
                page.close()
            setup.close()
        finally:
            browser.close()


def test_catalog_search_filters_the_table_as_you_type(live_server: str, tone_factory, tmp_path):
    """Typing narrows the table; Enter is not needed and the page stays put.

    The toolbar stays a plain GET form so the no-JS path is unchanged, and the HTMX
    request asks for the table alone, which is what keeps a large catalog from
    re-rendering the integrity card and the duplicate cross-check per keystroke.
    """
    source_root = tmp_path / "live-search"
    for name in ("alice", "bob", "carol"):
        (source_root / name).mkdir(parents=True)
    tone_factory("live-search/alice/one.wav", 330, duration=1.0)
    tone_factory("live-search/bob/one.wav", 440, duration=1.0)
    tone_factory("live-search/carol/one.wav", 550, duration=1.0)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        requests: list[str] = []
        page.on(
            "request",
            lambda request: requests.append(request.url) if "/ui/catalog" in request.url else None,
        )
        try:
            created = page.request.post(
                f"{live_server}/v1/data-sources",
                data=json.dumps(
                    {
                        "name": "Live search",
                        "path": str(source_root),
                        "sourceType": "folder",
                        "folderLayout": "flat",
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            assert created.ok, created.text()
            source_id = created.json()["source"]["id"]
            page.request.post(
                f"{live_server}/ui/enroll", form={"source_id": source_id, "selection": "all"}
            )
            _wait_until_speakers(page, live_server, 3)

            page.goto(f"{live_server}/ui/catalog", wait_until="load")
            region = page.locator("#catalog-speakers-region")
            assert region.locator("tbody tr").count() == 3

            requests.clear()
            page.locator("#catalog-query").press_sequentially("car", delay=40)
            page.wait_for_function(
                "() => document.querySelectorAll('#catalog-speakers-region tbody tr').length === 1"
            )

            # One request for three keystrokes: without the debounce each one
            # re-queried the server.
            searches = [url for url in requests if "speakersOnly" in url]
            assert len(searches) == 1, f"expected one debounced search, got {searches}"
            # The table alone comes back, so the integrity card is untouched.
            assert page.locator("#integrity").count() == 1
            assert page.locator("#catalog-query").count() == 1, "the page was swapped into itself"
            assert page.url.endswith("/ui/catalog"), "searching navigated away"
            assert "carol" in region.inner_text()

            # Enter still works for the no-JS-shaped interaction.
            page.locator("#catalog-query").fill("bob")
            page.locator("#catalog-query").press("Enter")
            page.wait_for_function(
                "() => document.querySelectorAll('#catalog-speakers-region tbody tr').length === 1"
            )
            assert "bob" in region.inner_text()
        finally:
            browser.close()


def _wait_until_speakers(page: Any, live_server: str, count: int, attempts: int = 60) -> None:
    """Poll the API until the background enrollment has registered `count` speakers."""
    for _ in range(attempts):
        registered = page.request.get(f"{live_server}/v1/speakers").json().get("speakers", [])
        if len(registered) >= count:
            return
        time.sleep(0.5)
    raise AssertionError(f"enrollment did not register {count} speakers")


def test_the_record_filter_quick_set_survives_its_own_preview(
    live_server: str, tone_factory, tmp_path
) -> None:
    """The filter card is still there after the preview has loaded into it.

    The preview is a nested ``hx-post`` inside the filter form, and htmx hands a
    nested element its ancestor's ``hx-target``. The form targets the whole region
    so a save can swap the card back, so the preview was writing into the region:
    its ``innerHTML`` swap deleted the card, its inputs and its save buttons a
    moment after load, leaving only the preview table. Asserted on the live DOM
    because the server response always contained the card.
    """
    source_root = tmp_path / "quick-filter"
    (source_root / "alice").mkdir(parents=True)
    tone_factory("quick-filter/alice/one.wav", 330, duration=2.0)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            created = page.request.post(
                f"{live_server}/v1/data-sources",
                data=json.dumps(
                    {
                        "name": "Quick filter",
                        "path": str(source_root),
                        "sourceType": "folder",
                        "folderLayout": "flat",
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            assert created.ok, created.text()
            source_id = created.json()["source"]["id"]

            page.goto(f"{live_server}/ui/enroll?source={source_id}", wait_until="load")
            # The preview fires on load, so wait for it to have landed.
            page.wait_for_selector("#filter-preview .filter-preview")
            page.wait_for_timeout(300)

            region = page.locator("#enroll-filters-region")
            assert region.locator("form").count() == 1, "the preview replaced the filter form"
            assert region.locator("#f-min-duration").count() == 1, "the filter inputs are gone"
            assert page.get_by_role("button", name="Filtreleri kaydet").count() == 1, (
                "the save button is gone"
            )
            # And the preview is still inside the box that owns it.
            assert page.locator("#enroll-filters-region > .filter-preview").count() == 0, (
                "the preview landed directly in the region instead of its own box"
            )
        finally:
            browser.close()


def test_theme_follows_the_os_when_no_choice_is_stored(live_server: str) -> None:
    """With no stored choice the OS preference drives the theme, live."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        context = browser.new_context(color_scheme="light")
        page = context.new_page()
        try:
            page.goto(live_server + "/ui/workspace", wait_until="load")
            page.wait_for_function("() => document.documentElement.dataset.theme === 'light'")
            page.emulate_media(color_scheme="dark")
            page.wait_for_function("() => document.documentElement.dataset.theme === 'dark'")
            assert page.locator("#theme-toggle").get_attribute("aria-pressed") == "true"
        finally:
            context.close()
            browser.close()


def test_legacy_deep_links_resolve_to_new_pages(live_server: str) -> None:
    """Old tab URLs remain safe redirects while their pages are phased out."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            page.goto(live_server + "/ui/workspace?tab=analysis", wait_until="load")
            assert page.url.endswith("/ui/analyze")
            assert page.locator("h1").inner_text() == "Ses analizi"

            page.goto(live_server + "/ui/library?tab=coherence", wait_until="load")
            assert page.url.endswith("/ui/catalog#integrity")
            assert page.locator("h1").inner_text() == "Konuşmacı kataloğu"
        finally:
            browser.close()


def test_specialist_legacy_pages_redirect_to_new_surfaces(live_server: str) -> None:
    """Retired presentation URLs resolve to the replacement UI pages."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            replacements = {
                "/ui/settings": "/ui/admin/settings",
                "/ui/architecture": "/ui/admin/system",
                "/ui/dashboard": "/ui/workspace",
                "/ui/benchmark-details?run=run-1": "/ui/admin/benchmarks?run=run-1",
            }
            for legacy, target in replacements.items():
                response = page.goto(live_server + legacy, wait_until="load")
                assert response is not None
                assert response.status == 200, legacy
                assert page.url.endswith(target), legacy
        finally:
            browser.close()


def test_language_switch_translates_the_whole_shell_and_persists(
    live_server: str,
) -> None:
    """TR/EN switching is a server-rendered link, so it also works without JS."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        context = browser.new_context()
        page = context.new_page()
        try:
            page.goto(live_server + "/ui/workspace", wait_until="load")
            assert page.locator("html").get_attribute("lang") == "tr"
            turkish_nav = page.locator(".side-nav a").first.inner_text()
            assert turkish_nav == translate("shell.nav.workspace", "tr")

            # The switch is a plain link, so it must not depend on JavaScript.
            switch = page.locator('.lang-switch a[hreflang="en"]')
            assert switch.count() == 1
            page.goto(switch.get_attribute("href"), wait_until="load")

            assert page.locator("html").get_attribute("lang") == "en"
            assert page.locator(".side-nav a").first.inner_text() == translate(
                "shell.nav.workspace", "en"
            )
            assert (
                page.locator("footer").inner_text().count(translate("shell.footer_tagline", "tr"))
                == 0
            )

            # The choice survives a fresh navigation of a different page.
            page.goto(live_server + "/ui/jobs", wait_until="load")
            assert page.locator("html").get_attribute("lang") == "en"
            assert page.locator("h1").inner_text() == translate("jobs.title", "en")

            # Every page of the shell translates, not just the workspace.
            for path, key in (
                ("/ui/sources", "src.title"),
                ("/ui/enroll", "enr.title"),
                ("/ui/analyze", "ana.title"),
                ("/ui/catalog", "cat.title"),
                ("/ui/admin/settings", "adm.settings"),
            ):
                page.goto(live_server + path, wait_until="load")
                assert translate(key, "tr") not in page.locator("body").inner_text(), path
        finally:
            browser.close()
