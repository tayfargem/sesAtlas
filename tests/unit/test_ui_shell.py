"""The operator shell must offer every destination, and only real ones.

The left panel is the primary navigation, so its contract is that each entry is a
link to a route that exists and that each screen marks the entry it belongs to. A
panel entry pointing at a removed route would leave an operator on a 404, and an
unhighlighted screen is a panel that cannot say where you are.

Transcription and Emotion are panel entries without their own page: they are
operations of the analysis form, reached by deep link. Those entries are covered
here too, because a deep link that lands on a form with nothing preselected is the
same defect as a dead link.
"""

import re

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from sa_app.api.analysis import ANALYSIS_OPERATION_FIELDS
from sa_app.api.app import create_app
from sa_app.api.routers.ui import _ANALYSIS_OPERATIONS, _NAV_ITEMS
from sa_app.ui.i18n import translate

#: Screens the panel must cover. Written out rather than derived from ``_NAV_ITEMS``
#: so that dropping a destination from the inventory is a test failure.
EXPECTED_DESTINATIONS = (
    ("/ui/workspace", "shell.nav.workspace"),
    ("/ui/sources", "shell.nav.sources"),
    ("/ui/enroll", "shell.nav.enroll"),
    ("/ui/analyze", "shell.nav.analyze"),
    ("/ui/analyze?operation=transcribe", "shell.nav.stt"),
    ("/ui/analyze?operation=emotion", "shell.nav.emotion"),
    ("/ui/source-analysis", "shell.nav.source_analysis"),
    ("/ui/jobs", "shell.nav.jobs"),
    ("/ui/catalog", "shell.nav.catalog"),
    ("/ui/admin/benchmarks", "shell.nav.benchmark"),
    ("/ui/admin/settings", "shell.nav.admin"),
)


def _panel(page: str) -> str:
    """The panel's own markup, so assertions cannot match another navigation level."""
    panel = re.search(r'<nav class="side-nav".*?</nav>', page, re.S)
    assert panel, "the shell has no side panel"
    return panel.group(0)


def _panel_links(page: str) -> list[str]:
    """The panel's own hrefs, with the order the template rendered them."""
    return re.findall(r'<a href="([^"]+)"', _panel(page))


def test_panel_lists_every_destination_in_order(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/workspace")

    assert _panel_links(page.text) == [href for href, _ in EXPECTED_DESTINATIONS]


def test_panel_entries_all_resolve(demo_config) -> None:
    """A destination the panel links to must answer, not 404 the operator."""
    with TestClient(create_app(demo_config)) as client:
        for href, _ in EXPECTED_DESTINATIONS:
            response = client.get(href)
            assert response.status_code == 200, f"{href} answered {response.status_code}"


def test_panel_and_router_agree_on_the_inventory() -> None:
    """The router owns the list, and this is where the panel is pinned to it."""
    assert [(item.href, item.label_key) for item in _NAV_ITEMS] == list(EXPECTED_DESTINATIONS)


def test_the_left_panel_is_the_shell_only_chrome(demo_config) -> None:
    """There is no top bar: the brand, status and both controls live in the panel.

    The panel is the only chrome, so a shell that drops the header but leaves one
    of these behind would strand it outside the panel's landmark.
    """
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/workspace").text

    assert "<header" not in page, "the shell still renders a top bar"
    sidebar = re.search(r'<aside class="sidebar".*?</aside>', page, re.S)
    assert sidebar, "the shell has no left panel"
    panel = sidebar.group(0)
    assert 'class="brand"' in panel
    assert '<nav class="side-nav"' in panel
    assert 'class="lang-switch"' in panel
    assert 'id="theme-toggle"' in panel
    assert 'id="job-strip"' in panel


def test_every_panel_entry_has_an_icon(demo_config) -> None:
    """Each entry pairs its icon with a visible label; the icon is not the message."""
    with TestClient(create_app(demo_config)) as client:
        panel = _panel(client.get("/ui/workspace").text)

    assert panel.count("<svg") == len(_NAV_ITEMS)


def test_every_screen_marks_its_own_panel_entry(demo_config) -> None:
    """``aria-current`` is how the panel says where the operator is.

    Scoped to the panel: the admin screens also mark their own sub-tabs, which is
    a separate navigation level and must not be confused with the primary one.
    """
    pages = {
        "/ui/workspace": "workspace",
        "/ui/sources": "sources",
        "/ui/enroll": "enroll",
        "/ui/analyze": "analyze",
        "/ui/source-analysis": "source-analysis",
        "/ui/jobs": "jobs",
        "/ui/catalog": "catalog",
        "/ui/admin/settings": "admin",
        "/ui/admin/settings/advanced": "admin",
        "/ui/admin/benchmarks": "benchmark",
        "/ui/admin/system": "admin",
    }
    with TestClient(create_app(demo_config)) as client:
        for href, key in pages.items():
            panel = _panel(client.get(href).text)
            marked = re.findall(r'<a href="([^"]+)" aria-current="page"', panel)
            expected = [item.href for item in _NAV_ITEMS if item.key == key]
            assert len(expected) == 1, f"{key} is not a unique panel entry"
            assert marked == expected, f"{href} marks {marked}, expected {expected}"


@pytest.fixture
def source_id(demo_config, tmp_path):
    """A registered folder source with one audio file, so the analysis form renders.

    The operation picker lives inside the "a source is selected" branch, so a deep
    link cannot be checked against the bare page.
    """
    root = tmp_path / "recordings" / "alice"
    root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Shell recordings", "path": str(root.parent), "sourceType": "folder"},
        )
    assert added.status_code == 200
    return added.json()["source"]["id"]


def test_deep_link_preselects_the_operation(demo_config, source_id) -> None:
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/analyze?source={source_id}&operation=transcribe").text

    picker = re.search(r'<fieldset class="operation-picker">.*?</fieldset>', page, re.S)
    assert picker, "the operation picker did not render"
    checked = re.findall(
        r'<input type="radio"[^>]*name="operation" value="([^"]+)"[^>]*checked', picker.group(0)
    )
    assert checked == ["transcribe"], f"preselected {checked} instead of the deep link"
    # Every card carries its description, not just its label.
    for name, _, help_key in _ANALYSIS_OPERATIONS:
        assert f'id="op-{name}"' in picker.group(0), f"{name} has no radio card"
        assert translate(help_key, "tr") in picker.group(0), f"{name} has no help text"


def test_operation_picker_defaults_to_the_first_card(demo_config, source_id) -> None:
    """Without a deep link the first radio is explicitly checked.

    A radio group with nothing checked would still submit the router default
    (`identify`), which would look like no choice at all.
    """
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/analyze?source={source_id}").text

    picker = re.search(r'<fieldset class="operation-picker">.*?</fieldset>', page, re.S)
    assert picker
    checked = re.findall(
        r'<input type="radio"[^>]*name="operation" value="([^"]+)"[^>]*checked', picker.group(0)
    )
    assert checked == [_ANALYSIS_OPERATIONS[0][0]]


def test_deep_link_marks_its_own_panel_entry(demo_config) -> None:
    """Transcription is its own function even though Analysis hosts the form."""
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/analyze?operation=transcribe").text
        emotion = client.get("/ui/analyze?operation=emotion").text
        plain = client.get("/ui/analyze").text

    def current(text: str) -> str:
        marked = re.search(
            r'<a href="[^"]+" aria-current="page"[^>]*>\s*<svg.*?</svg>\s*<span>(.*?)</span>',
            _panel(text),
            re.S,
        )
        assert marked, "no panel entry is marked current"
        return marked.group(1).strip()

    assert current(page) == translate("shell.nav.stt", "tr")
    assert current(emotion) == translate("shell.nav.emotion", "tr")
    assert current(plain) == translate("shell.nav.analyze", "tr")


def test_picking_a_source_keeps_the_deep_linked_operation(demo_config) -> None:
    """The source picker is a GET form; it must not drop the operation on the way."""
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/analyze?operation=transcribe").text

    assert '<input type="hidden" name="operation" value="transcribe">' in page


def test_an_unknown_operation_is_ignored_rather_than_rejected(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        response = client.get("/ui/analyze?operation=nonsense")

    assert response.status_code == 200
    assert 'value="nonsense"' not in response.text


def test_every_operation_the_panel_deep_links_is_offered_by_the_form() -> None:
    """A deep link naming an operation the picker lacks would preselect nothing."""
    linked = {
        item.href.split("operation=", 1)[1] for item in _NAV_ITEMS if "operation=" in item.href
    }
    offered = {name for name, _, _ in _ANALYSIS_OPERATIONS}

    assert linked
    assert linked <= offered


#: The operation-dependent controls, as the CSS addresses them.
OPERATION_CONTROLS = {"metric": "analysis-metric", "speaker_id": "analysis-speaker"}


def _operation_regions(page: str) -> list[tuple[set[str], str]]:
    """Every `data-op` region as (operations, markup), for field-scope assertions."""
    return [
        (set(ops.split()), body)
        for ops, body in re.findall(
            r'<div class="operation-field" data-op="([^"]*)">(.*?)\n        </div>',
            page,
            re.S,
        )
    ]


def _region_for(page: str, control: str) -> tuple[set[str], str]:
    matches = [ops for ops, body in _operation_regions(page) if control in body]
    assert len(matches) == 1, f"{control} matched {len(matches)} regions"
    return matches[0], next(body for ops, body in _operation_regions(page) if control in body)


def test_a_control_is_offered_only_where_its_operation_reads_it(demo_config, source_id) -> None:
    """A visible control that the worker ignores promises an effect the run lacks.

    ``data-op`` is the CSS's only input, so it has to mirror
    ``ANALYSIS_OPERATION_FIELDS`` exactly: a missing entry leaves a field that can
    never be shown, and an extra one shows it for an operation that ignores it.
    """
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/analyze?source={source_id}").text

    assert {name for name, _, _ in _ANALYSIS_OPERATIONS} == set(ANALYSIS_OPERATION_FIELDS)
    for field, control in OPERATION_CONTROLS.items():
        offered, _ = _region_for(page, control)
        expected = {
            operation for operation, reads in ANALYSIS_OPERATION_FIELDS.items() if field in reads
        }
        assert offered == expected, (
            f"{control} is offered to {sorted(offered)}, but only {sorted(expected)} "
            f"read {field}"
        )


def test_the_metric_select_is_not_offered_to_operations_that_ignore_it(
    demo_config, source_id
) -> None:
    """identify, emotion and transcribe cannot be changed by a similarity metric.

    ``identify`` maps to ``identify_metrics``, which evaluates the four metrics
    unconditionally, and emotion/transcription never score an embedding, so a
    metric control offered there would be a lie about what the run does.
    """
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/analyze?source={source_id}").text

    offered, _ = _region_for(page, "analysis-metric")
    assert offered == {"verify", "process"}


def test_verification_offers_enrolled_speakers_instead_of_a_free_text_id(
    demo_config, source_id
) -> None:
    """The speaker choice is a select over the catalog, so a typo cannot be submitted.

    A free-text field produced a plausible-looking verification against a speaker
    that does not exist; verification loads a profile for the active model, so the
    only values that can work are the enrolled ones.
    """
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/analyze?source={source_id}&operation=verify").text

    _, body = _region_for(page, "analysis-speaker")
    assert '<select id="analysis-speaker" name="speaker_id">' in body
    assert '<input id="analysis-speaker"' not in page
    # An empty catalog says so instead of offering an empty picker.
    assert translate("ana.verify_no_speakers", "tr") in body


def test_an_enrolled_speaker_becomes_a_verify_choice(demo_config, tmp_path) -> None:
    """Once a speaker is enrolled, verification offers it rather than typing its id."""
    root = tmp_path / "recordings" / "alice"
    root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate * 2, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Verify recordings", "path": str(root.parent), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source = added.json()["source"]["id"]

        enrolled = client.post(
            "/ui/enroll", data={"source_id": source, "selection": "all"}, follow_redirects=False
        )
        assert enrolled.status_code == 303

        page = client.get(f"/ui/analyze?source={source}&operation=verify").text
        _, body = _region_for(page, "analysis-speaker")
        assert "alice" in body
        assert translate("ana.verify_no_speakers", "tr") not in body

        accepted = client.post(
            "/ui/analyze",
            headers={"HX-Request": "true"},
            data={
                "source_id": source,
                "relative_path": "alice/sample.wav",
                "operation": "verify",
                "speaker_id": "alice",
            },
        )
        assert accepted.status_code == 200
        assert accepted.text.strip().startswith('<div id="analysis-job-region"')


def test_a_stale_verify_speaker_is_rejected_rather_than_run(demo_config, tmp_path) -> None:
    """The page may sit open while the catalog changes underneath it.

    A select cannot produce a typo, but it can still carry a speaker that was
    merged or removed after the page was rendered, and that must fail as a form
    error rather than deep inside the worker.
    """
    root = tmp_path / "recordings" / "alice"
    root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Verify recordings", "path": str(root.parent), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source = added.json()["source"]["id"]

        rejected = client.post(
            "/ui/analyze",
            data={
                "source_id": source,
                "relative_path": "alice/sample.wav",
                "operation": "verify",
                "speaker_id": "ghost",
            },
        )
        assert rejected.status_code == 422
        assert translate("error.verify_unknown_speaker", "tr") in rejected.text


def test_a_hidden_metric_is_dropped_before_the_run_sees_it(demo_config, source_id) -> None:
    """A hidden control still submits, so the router has to drop what it ignores.

    The metric picker is hidden for emotion and transcription but keeps its value
    in the DOM, so choosing one and then switching operation would otherwise post
    ``metric=hamming`` to a run that never reads it. The dropped value is asserted
    where it is decided, not in the rendered card.
    """
    payloads: list[dict[str, object]] = []

    with TestClient(create_app(demo_config)) as client:
        import sa_app.api.routers.ui as ui_router

        original = ui_router._run_ui_analysis

        def capture(app, source, path, payload, handle):  # type: ignore[no-untyped-def]
            payloads.append(payload)
            return original(app, source, path, payload, handle)

        ui_router._run_ui_analysis = capture
        try:
            for operation in ("emotion", "transcribe", "identify"):
                payloads.clear()
                started = client.post(
                    "/ui/analyze",
                    headers={"HX-Request": "true"},
                    data={
                        "source_id": source_id,
                        "relative_path": "alice/sample.wav",
                        "operation": operation,
                        "metric": "hamming",
                    },
                )
                assert started.status_code == 200, f"{operation} answered {started.status_code}"
                assert payloads, f"{operation} never queued a run"
                assert payloads[0]["metric"] is None, f"{operation} kept a metric it never reads"

            # The two operations that do read it keep the operator's choice.
            payloads.clear()
            process = client.post(
                "/ui/analyze",
                headers={"HX-Request": "true"},
                data={
                    "source_id": source_id,
                    "relative_path": "alice/sample.wav",
                    "operation": "process",
                    "metric": "hamming",
                },
            )
            assert process.status_code == 200
            assert payloads[0]["metric"] == "hamming"
        finally:
            ui_router._run_ui_analysis = original
