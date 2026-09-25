"""Playwright smoke test for the composed workspace page.

Loads the real UI over an in-process uvicorn server, clicks through the five
tabs, verifies the enrollment/analysis submit buttons are not stuck disabled
after tab switches, and exercises the player modal Esc/focus-restore path
(UIfix.md B5). Skips cleanly when Playwright is not installed or when no
browser binary has been downloaded (``playwright install chromium``).
"""

import base64
import json
import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
import uvicorn

from speaker_recognition.api.app import create_app

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import Page, sync_playwright  # noqa: E402

_TABS = ("sources", "register", "analysis", "catalog", "coherence")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _serve(config: Any) -> Iterator[str]:
    app = create_app(config)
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


@pytest.fixture
def live_server_with_min_duration(demo_config) -> Iterator[str]:
    """Same server with a real minimum duration so the precheck has a limit."""
    demo_config.audio.min_file_duration_seconds = 1.0
    yield from _serve(demo_config)


def _active_panel(page: Page, tab: str) -> bool:
    return page.evaluate(f"document.getElementById('panel-{tab}').classList.contains('active')")


def test_workspace_keyboard_and_responsive_layout_regression(live_server: str) -> None:
    """Keyboard tabs and narrow layouts remain usable without page overflow."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        context = browser.new_context(viewport={"width": 390, "height": 844})
        page = context.new_page()
        try:
            page.goto(live_server + "/ui/workspace", wait_until="load")
            page.wait_for_selector("#libtab-register")

            # The tablist is keyboard navigable and moves focus with selection.
            page.focus("#libtab-register")
            page.keyboard.press("ArrowRight")
            assert page.evaluate("document.activeElement.id") == "libtab-analysis"
            assert page.get_attribute("#libtab-analysis", "aria-selected") == "true"
            page.keyboard.press("End")
            assert page.evaluate("document.activeElement.id") == "libtab-coherence"

            # At phone width the workspace collapses to one column and does not
            # create an accidental horizontal scroll region.
            assert page.evaluate(
                "() => getComputedStyle(document.querySelector('.workspace'))"
                ".gridTemplateColumns.split(' ').length"
            ) == 1
            assert page.evaluate(
                "() => document.documentElement.scrollWidth <= window.innerWidth + 1"
            )

            # The compact layout keeps primary controls inside the viewport.
            page.click("#libtab-register")
            assert page.locator("#en-submit").bounding_box()["width"] <= 390
            page.click("#libtab-analysis")
            assert page.locator("#submit").bounding_box()["width"] <= 390
        finally:
            context.close()
            browser.close()


    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            page.goto(live_server + "/ui/workspace", wait_until="load")
            assert "Çalışma Alanı" in page.title()

            # All five tabs render and activate their panel when clicked.
            for tab in _TABS:
                page.click(f'button[data-libtab="{tab}"]')
                assert page.get_attribute(f"#libtab-{tab}", "aria-selected") == "true"
                assert _active_panel(page, tab), f"panel-{tab} did not activate"

            # Submit buttons are not stuck disabled after tab switching.
            page.click('button[data-libtab="register"]')
            assert page.is_enabled("#en-submit")
            page.click('button[data-libtab="analysis"]')
            assert page.is_enabled("#submit")

            # Player modal: opens with focus inside, Esc closes and restores the
            # trigger element (B5 regression guard).
            page.click('button[data-libtab="register"]')
            page.focus("#libtab-register")
            page.evaluate("window.sesatlasPlayer.browse('__missing__', 'Deneme')")
            page.wait_for_selector("#spModal.visible")
            focused = page.evaluate("document.activeElement && document.activeElement.id")
            assert focused == "spModalClose"
            page.keyboard.press("Escape")
            assert not page.is_visible("#spModal")
            restored = page.evaluate("document.activeElement && document.activeElement.id")
            assert restored == "libtab-register"
        finally:
            browser.close()


def test_workspace_remembers_last_tab_but_honours_deep_links(live_server: str) -> None:
    """Last visited tab is restored; an explicit ?tab= still wins."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            page.goto(live_server + "/ui/workspace", wait_until="load")
            page.click('button[data-libtab="catalog"]')
            page.wait_for_function("() => localStorage.getItem('sesatlas-last-tab') === 'catalog'")

            # Plain reload comes back to the remembered tab, not the default.
            page.goto(live_server + "/ui/workspace", wait_until="load")
            assert _active_panel(page, "catalog")

            # An explicit deep link still overrides the remembered tab.
            page.goto(live_server + "/ui/workspace?tab=coherence", wait_until="load")
            assert _active_panel(page, "coherence")
        finally:
            browser.close()


def test_catalog_focus_returns_after_rename_and_merge(live_server: str, tone_factory) -> None:
    """Cancelling a rename or closing the merge panel returns focus to the opener."""
    audio = tone_factory("speaker.wav", 300, duration=1.0)
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            # The catalog needs at least one speaker before rename is reachable.
            page.goto(live_server + "/ui/workspace", wait_until="load")
            page.evaluate(
                """async (b64) => {
                    const bin=atob(b64);const bytes=new Uint8Array(bin.length);
                    for(let i=0;i<bin.length;i++)bytes[i]=bin.charCodeAt(i);
                    const form=new FormData();
                    form.append('speaker_id','FOCUS-TEST');
                    form.append('audio_files',new File([bytes],'speaker.wav',{type:'audio/wav'}));
                    await window.sesatlasRequest('/v1/enrollment',{method:'POST',body:form});
                }""",
                base64.b64encode(audio.read_bytes()).decode(),
            )
            page.goto(live_server + "/ui/workspace?tab=catalog", wait_until="load")
            page.wait_for_selector('#panel-catalog [data-action="start-rename"]')

            # Merge panel: opening moves focus in, cancelling returns it.
            page.click('#panel-catalog [data-action="toggle-merge"]')
            assert page.evaluate("document.activeElement.id") == "mergeSource"
            page.click('#panel-catalog [data-action="cancel-merge"]')
            assert page.evaluate("document.activeElement.dataset.action") == "toggle-merge"

            # Rename: cancelling returns focus to that row's rename button.
            page.evaluate("window.sesatlasCatalog.render()")
            page.click('#panel-catalog [data-action="start-rename"]')
            assert page.evaluate("document.activeElement.id") == "rnInput"
            page.click('#panel-catalog [data-action="cancel-rename"]')
            assert page.evaluate("document.activeElement.dataset.action") == "start-rename"
        finally:
            browser.close()


def test_settings_anchors_and_architecture_live_readout(live_server: str) -> None:
    """Settings deep links switch category tabs; architecture shows live /ready."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            # "Arama" lives under Eşleştirme, not the default Temel category.
            page.goto(live_server + "/ui/settings#cfg-arama", wait_until="load")
            page.wait_for_selector("#cfg-arama")
            assert page.is_visible("#cfg-arama")
            # Two-column field grid inside a section.
            assert (
                page.evaluate(
                    "() => getComputedStyle(document.querySelector('#cfg-arama .field-grid'))"
                    ".gridTemplateColumns.split(' ').length"
                )
                == 2
            )

            # The architecture page reports a live /ready probe.
            page.goto(live_server + "/ui/architecture", wait_until="load")
            page.wait_for_function(
                "() => document.getElementById('live').textContent.includes('Canlı')"
            )
            live = page.inner_text("#live")
            assert "ms" in live and "blok etkin" in live
        finally:
            browser.close()


def test_theme_toggle_exposes_aria_pressed_and_follows_system(live_server: str) -> None:
    """aria-pressed tracks the light theme and the OS preference is honoured."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        # Start from a dark system preference with no stored choice.
        context = browser.new_context(color_scheme="dark")
        page = context.new_page()
        try:
            page.goto(live_server + "/ui/workspace", wait_until="load")
            page.wait_for_function("() => document.getElementById('themeToggle') !== null")
            toggle = page.locator("#themeToggle")
            assert toggle.get_attribute("aria-pressed") == "false"

            # Clicking flips the state and the exposed ARIA value with it.
            toggle.click()
            assert toggle.get_attribute("aria-pressed") == "true"
            assert page.evaluate("document.documentElement.dataset.theme") == "light"
            toggle.click()
            assert toggle.get_attribute("aria-pressed") == "false"

            # With an explicit choice stored, an OS-level change must not win.
            page.evaluate("() => localStorage.setItem('sesatlas-theme', 'light')")
            page.emulate_media(color_scheme="dark")
            page.reload(wait_until="load")
            assert page.evaluate("document.documentElement.dataset.theme") == "light"

            # Without a stored choice the page follows a live OS preference change.
            page.evaluate("() => localStorage.removeItem('sesatlas-theme')")
            page.reload(wait_until="load")
            assert page.evaluate("document.documentElement.dataset.theme") == "dark"
            page.emulate_media(color_scheme="light")
            page.wait_for_function("() => document.documentElement.dataset.theme === 'light'")
            assert toggle.get_attribute("aria-pressed") == "true"
        finally:
            context.close()
            browser.close()


def test_job_strip_backs_off_when_idle_and_shows_eta(live_server: str) -> None:
    """Idle polling drops to 5s and the strip extrapolates a remaining time."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        polls: list[str] = []
        page.on("request", lambda r: polls.append(r.url) if "/v1/jobs/active" in r.url else None)
        try:
            page.goto(live_server + "/ui/workspace", wait_until="load")
            # No job is running, so the first poll must be the idle one.
            page.wait_for_function("() => window.sesatlasJobStrip !== undefined")
            page.wait_for_timeout(1500)
            assert len(polls) == 1, f"expected a single idle poll, got {polls}"

            # Serve an in-flight job: polling must speed back up and the strip
            # must extrapolate 60s/3 done over 7 remaining == 2 dk 20 sn.
            page.route(
                "**/v1/jobs/active",
                lambda route: route.fulfill(
                    content_type="application/json",
                    body=json.dumps(
                        {
                            "active": True,
                            "phase": "analyze",
                            "state": "running",
                            "done": 3,
                            "total": 10,
                            "percent": 30,
                            "elapsedSeconds": 60,
                            "controllable": True,
                            "currentFile": "a.wav",
                        }
                    ),
                ),
            )
            page.evaluate("window.sesatlasJobStrip.refresh()")
            page.wait_for_function(
                "() => document.getElementById('appJobStrip')"
                "&&!document.getElementById('appJobStrip').hidden"
            )
            assert "2 dk 20 sn kaldı" in page.inner_text("#appJobStrip")
            page.wait_for_timeout(1500)
            # A job is now active, so polling resumed at the fast interval.
            assert len(polls) >= 2, f"expected fast polling while active, got {polls}"
        finally:
            browser.close()


def test_dashboard_prefers_persist_and_two_run_compare(live_server: str) -> None:
    """Dashboard keeps per-dataset prefs across reloads and compares two runs."""
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            page.goto(live_server + "/ui/dashboard", wait_until="load")
            page.wait_for_function("document.getElementById('dataset').options.length > 0")

            # Nothing is persisted until the operator touches a control.
            assert page.evaluate("() => localStorage.getItem('sesatlas-benchmark-prefs')") is None

            # Two synthetic runs so the compare view has something to compare.
            page.evaluate(
                """() => {
                    const mk = (id, top1, rtf) => ({
                      id, kind:'identification', completedAt:'2026-09-24T10:00:00Z',
                      scope:{testDataset:{rows:10}}, durationSeconds: rtf*100,
                      report:{models:[{model:'m', top1Accuracy:top1, knownRecall:top1,
                        unknownRejectionRate:0.5, processingErrorRate:0, rtf:rtf,
                        p95LatencyMs:20, filesPerSecond:5}]}});
                    records=[mk('a',0.8,0.5),mk('b',0.9,0.4)];
                    selected=0;render();
                }"""
            )

            # Marking two runs reveals the compare panel with deltas.
            page.evaluate("toggleCompare('a')")
            page.evaluate("toggleCompare('b')")
            page.wait_for_selector("#compare:not([hidden])")
            compare = page.inner_text("#compareBody")
            # Top-1 rose 80.0% -> 90.0% and RTF fell (both marked as improvements).
            assert "80.0%" in compare and "90.0%" in compare
            assert "+10.0% ▲" in compare
            assert "-0.100 ▲" in compare  # lower RTF is an improvement

            # Persist a threshold, reload, and confirm the value survives.
            page.fill("#threshold", "0.42")
            page.dispatch_event("#threshold", "change")
            page.wait_for_function(
                "() => localStorage.getItem('sesatlas-benchmark-prefs') !== null"
            )
            page.reload(wait_until="load")
            page.wait_for_function("document.getElementById('threshold').value === '0.42'")
        finally:
            browser.close()


def test_enrollment_precheck_rejects_short_file_before_upload(
    live_server_with_min_duration: str, tone_factory
) -> None:
    """A file shorter than audio.min_file_duration_seconds is dropped client-side."""
    short = tone_factory("short.wav", 300, duration=0.4)
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            base = live_server_with_min_duration
            page.goto(base + "/ui/workspace?tab=register", wait_until="load")
            # Wait for /v1/config so the precheck knows the configured minimum.
            page.wait_for_function("document.getElementById('en-hardFilter') !== null")
            page.set_input_files("#en-audioFiles", str(short))
            page.wait_for_function(
                "document.getElementById('en-fileSummary')"
                "&&document.getElementById('en-fileSummary').textContent.includes('süre sınırı')",
                timeout=15000,
            )
            # The short file is listed as rejected and no longer staged for upload.
            assert "elendi" in page.inner_text("#en-fileSummary")
            assert page.inner_text("#en-message").strip() != ""
        finally:
            browser.close()


def test_registered_source_inventory_loads_on_entry_to_bulk(
    live_server: str, tone_factory, tmp_path
) -> None:
    """The bulk form loads the selected source's inventory by itself.

    Regression guard: the data-source select is pre-populated, so waiting for a
    change event left the summary at "0 konuşmacı" even though the folder held
    audio. Entering the source-based bulk flow must scan it immediately, show a
    read-only overview in "Tüm kişiler" and checkboxes only in "Listeden seç".
    """
    root = tmp_path / "bulk-src"
    (root / "SpeakerA").mkdir(parents=True)
    (root / "SpeakerB").mkdir(parents=True)
    tone_factory("bulk-src/SpeakerA/a1.wav", 300, duration=0.5)
    tone_factory("bulk-src/SpeakerA/a2.wav", 300, duration=0.5)
    tone_factory("bulk-src/SpeakerB/b1.wav", 500, duration=0.5)
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception as exc:  # pragma: no cover - environment dependent
            pytest.skip(f"Chromium browser not installed for Playwright: {exc}")
        page = browser.new_page()
        try:
            # Register before the page loads: the widget reads the source list once.
            response = page.request.post(
                f"{live_server}/v1/data-sources",
                data={
                    "name": "bulk-src",
                    "path": str(root),
                    "sourceType": "folder",
                    "folderLayout": "flat",
                },
            )
            assert response.ok, response.text()

            page.goto(live_server + "/ui/workspace?tab=register", wait_until="load")
            page.wait_for_selector('[data-en-mode="bulk"]')

            # The third record mode no longer reads "Kayıt kaydet".
            assert "Çok Konuşmacılı Kayıt" in page.inner_text("#en-modes")
            assert "Kayıt Kaydet" not in page.inner_text("#en-modes")

            page.click('[data-en-mode="bulk"]')
            page.select_option("#en-batchOrigin", "source")
            # No interaction with #en-batchDataSource: the form must scan on entry.
            page.wait_for_function(
                "() => document.getElementById('en-bulkPreview')"
                "&&document.getElementById('en-bulkPreview').innerText.includes('2 konuşmacı')",
                timeout=15000,
            )
            assert "3 dosya" in page.inner_text("#en-bulkPreview")
            assert page.is_visible("#en-batchSpeakersField")
            assert page.locator("#en-batchSpeakers .pick").count() == 2
            # "Tüm kişiler" is an overview: no checkboxes, no selection actions.
            assert page.locator("#en-batchSpeakers input[type=checkbox]").count() == 0
            assert page.locator("#en-speakerActions").is_hidden()

            # "Listeden seç" turns the same rows into a real selection.
            page.select_option("#en-batchSelection", "selected")
            page.wait_for_function(
                "() => document.querySelectorAll("
                "'#en-batchSpeakers input[type=checkbox]').length === 2"
            )
            assert page.locator("#en-speakerActions").is_visible()
        finally:
            browser.close()
