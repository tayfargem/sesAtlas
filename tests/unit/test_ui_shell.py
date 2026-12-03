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
from pathlib import Path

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
    ("/ui/tts", "shell.nav.tts"),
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
            f"{control} is offered to {sorted(offered)}, but only {sorted(expected)} read {field}"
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


def test_the_metric_select_names_the_metric_instead_of_offering_automatic(
    demo_config, source_id
) -> None:
    """The form must show the metric a run will really score with.

    An "automatic" choice only resolves back to ``search.metric`` at submit time,
    so it hides which metric the resulting score is on while offering a fifth
    option that is not one. Every option is preselected from the configured
    pipeline metric instead.
    """
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/analyze?source={source_id}").text

    _, body = _region_for(page, "analysis-metric")
    values = re.findall(r'<option value="([^"]*)"', body)
    assert values == ["cosine", "l2", "hamming", "hybrid"]
    assert f'<option value="{demo_config.search.metric}" selected>' in body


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


def test_the_stored_theme_is_applied_before_the_first_paint(demo_config) -> None:
    """The stored choice is set inline, not from the deferred app.js.

    ``app.js`` is deferred, so it runs after parsing. Until then ``<html>`` carries
    no ``data-theme`` and the dark media query decides: on an OS set to dark with a
    stored light choice the page painted dark and then corrected itself, which is
    the "it becomes black, then white again" flash. A regression here means the
    inline snippet in ``base.html`` was dropped or its key no longer matches
    ``THEME_KEY`` in ``app.js``.
    """
    from importlib.resources import files

    base = files("sa_app.ui.templates").joinpath("base.html").read_text(encoding="utf-8")
    inline = re.search(r"<script>(?P<body>.*?)</script>", base, re.S | re.I)
    assert inline, "base.html has no inline theme script"
    body = inline.group("body")
    # Not deferred: a deferred snippet runs after parsing, which is the bug.
    assert "defer" not in body.lower(), "the pre-paint theme snippet must not be deferred"
    key = re.search(r'getItem\("([^"]+)"\)', body)
    assert key, "the inline snippet does not read a stored theme"
    assert key.group(1) in app_js_theme_key(), (
        f"base.html reads {key.group(1)!r} but app.js uses a different key"
    )
    assert "documentElement" in body and "dataset.theme" in body, (
        "the inline snippet does not set data-theme on <html>"
    )


#: The localStorage key app.js reads, so the template and the script cannot drift.
_JS_THEME_KEY = re.compile(r'THEME_KEY\s*=\s*"([^"]+)"')


def app_js_theme_key() -> str:
    """The key app.js stores the theme under."""
    from importlib.resources import files

    source = files("sa_app.ui").joinpath("static/app.js").read_text(encoding="utf-8")
    found = _JS_THEME_KEY.search(source)
    assert found, "app.js no longer defines THEME_KEY"
    return found.group(1)


def test_catalog_search_filters_without_pressing_enter(demo_config, tmp_path) -> None:
    """Typing filters the table; Enter is no longer required.

    The toolbar is still a plain GET form so the no-JS path is unchanged, and the
    HTMX request carries ``speakersOnly`` so only the table comes back. Without
    that flag the route returns the whole page and the swap nests a second copy of
    the page inside the region, duplicating every id on it.
    """
    root = tmp_path / "recordings" / "alice"
    root.mkdir(parents=True)
    sample_rate = 16000
    time_axis = np.arange(sample_rate, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220 * time_axis)).astype(np.float32)
    sf.write(root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Search", "path": str(root.parent), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source = added.json()["source"]["id"]
        client.post("/ui/enroll", data={"source_id": source, "selection": "all"})

        page = client.get("/ui/catalog").text
        assert 'hx-get="/ui/catalog"' in page
        assert 'hx-target="#catalog-speakers-region"' in page
        # The debounce is the frozen-screen guard: without it every keystroke
        # re-queries the server.
        assert "delay:300ms" in page
        assert 'hx-vals=\'{"speakersOnly": "1"}\'' in page, (
            "the HTMX search does not request the table alone"
        )
        # The no-JS form is still a GET to the page, not to the partial.
        assert 'action="/ui/catalog" class="catalog-toolbar"' in page
        assert 'id="catalog-speakers-region"' in page

        partial = client.get("/ui/catalog?q=alice&speakersOnly=1")
        assert partial.status_code == 200
        assert 'id="catalog-speakers-region"' in partial.text
        # The region alone, not the page around it.
        assert "integrity" not in partial.text
        assert "alice" in partial.text


def test_a_search_that_matches_nothing_does_not_look_like_an_empty_catalog(
    demo_config, tmp_path
) -> None:
    """No match and no speakers are different answers, so they read differently."""
    root = tmp_path / "recordings" / "alice"
    root.mkdir(parents=True)
    sample_rate = 16000
    time_axis = np.arange(sample_rate, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220 * time_axis)).astype(np.float32)
    sf.write(root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        # With nothing enrolled at all the catalog really is empty.
        empty = client.get("/ui/catalog?speakersOnly=1").text
        assert translate("cat.empty.title", "tr") in empty

        added = client.post(
            "/v1/data-sources",
            json={"name": "Search", "path": str(root.parent), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source = added.json()["source"]["id"]
        client.post("/ui/enroll", data={"source_id": source, "selection": "all"})

        # A populated catalog filtered to nothing must not claim to be empty.
        miss = client.get("/ui/catalog?q=nobody&speakersOnly=1").text
        assert translate("cat.nomatch.title", "tr", query="nobody") in miss
        assert translate("cat.empty.title", "tr") not in miss


def test_the_speaker_heading_reports_the_catalog_size_behind_a_filter(
    demo_config, tmp_path
) -> None:
    """A filtered table says how many of the catalog it is showing.

    "1 speaker" reads as the whole catalog; only the region knows the difference
    between the rows it matched and the rows the catalog holds.
    """
    root = tmp_path / "recordings"
    sample_rate = 16000
    time_axis = np.arange(sample_rate, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220 * time_axis)).astype(np.float32)
    for name in ("alice", "bob"):
        (root / name).mkdir(parents=True)
        sf.write(root / name / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Search", "path": str(root), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source = added.json()["source"]["id"]
        client.post("/ui/enroll", data={"source_id": source, "selection": "all"})

        unfiltered = client.get("/ui/catalog?speakersOnly=1").text
        assert "2 konuşmacı" in unfiltered
        assert "2 / 2" not in unfiltered, "an unfiltered table has nothing to compare against"

        filtered = client.get("/ui/catalog?q=alice&speakersOnly=1").text
        assert re.search(r"1\s*/\s*2", filtered), (
            "a filtered table does not report the catalog size"
        )


def _enroll_three(demo_config, client, root: Path) -> None:
    """Enrol alice, bob and 5Forward so the index has letters and a digit bucket."""
    sample_rate = 16000
    time_axis = np.arange(sample_rate, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220 * time_axis)).astype(np.float32)
    for name in ("alice", "bob", "5Forward"):
        (root / name).mkdir(parents=True, exist_ok=True)
        sf.write(root / name / "sample.wav", tone, sample_rate)
    added = client.post(
        "/v1/data-sources",
        json={"name": "Index", "path": str(root), "sourceType": "folder"},
    )
    assert added.status_code == 200
    source = added.json()["source"]["id"]
    client.post("/ui/enroll", data={"source_id": source, "selection": "all"})


def test_the_catalog_offers_an_a_to_z_index_over_its_speakers(demo_config, tmp_path) -> None:
    """An index needs an alphabetical list to index, and links that carry the filter.

    Digits have no letter, so they file under one bucket rather than becoming
    unreachable from the bar.
    """
    root = tmp_path / "indexed"
    with TestClient(create_app(demo_config)) as client:
        _enroll_three(demo_config, client, root)
        page = client.get("/ui/catalog").text

    assert "letter-index" in page
    assert "letter=0-9" in page, "a digit-leading id must still be reachable"
    assert "letter=A" in page
    assert "letter=B" in page
    # Only letters that have speakers, so the bar is not 26 dead links.
    assert "letter=Z" not in page


def test_a_letter_filter_narrows_the_catalog_and_keeps_the_search(demo_config, tmp_path) -> None:
    """A letter is a range over the sorted list, composable with the search box."""
    root = tmp_path / "lettered"
    with TestClient(create_app(demo_config)) as client:
        _enroll_three(demo_config, client, root)
        only_b = client.get("/ui/catalog?letter=B").text

    assert "1 konuşmacı" in only_b
    link = re.search(r'href="(/ui/catalog\?letter=[^"]+)"', only_b)
    assert link, "a letter must be a link, not inert text"
    assert "includeInactive" not in link.group(1)


def test_an_unset_letter_shows_the_whole_catalog(demo_config, tmp_path) -> None:
    """A bucket of "" would otherwise filter every speaker out of the list."""
    root = tmp_path / "unfiltered"
    with TestClient(create_app(demo_config)) as client:
        _enroll_three(demo_config, client, root)
        page = client.get("/ui/catalog").text

    assert "3 konuşmacı" in page


def test_an_unknown_letter_is_ignored_rather_than_emptying_the_catalog(
    demo_config, tmp_path
) -> None:
    """A hand-edited URL must not look like an empty catalog."""
    root = tmp_path / "bogus-letter"
    with TestClient(create_app(demo_config)) as client:
        _enroll_three(demo_config, client, root)
        page = client.get("/ui/catalog?letter=%21%21").text

    assert "3 konuşmacı" in page


def _catalog_region(page: str) -> str:
    """Just the speaker-table region.

    Every page embeds the whole i18n catalogue as JSON, so an assertion about a
    user-visible string has to be scoped to the markup that renders it.
    """
    start = page.index('id="catalog-speakers-region"')
    return page[start : page.index("</section>", start)]


def test_the_catalog_table_is_paged_and_the_toolbar_says_so(demo_config, tmp_path) -> None:
    """Every row carries a checkbox, two links and an edit form, so the page is bounded.

    The bulk action reaches the boxes on screen; once the table is paginated that is
    no longer the whole catalog, and the toolbar has to say so rather than let an
    operator delete page 1 believing they selected all 60.
    """
    root = tmp_path / "paged"
    with TestClient(create_app(demo_config)) as client:
        _enroll_three(demo_config, client, root)
        region = _catalog_region(client.get("/ui/catalog").text)

    # Fewer rows than the per-page bound is not a pager, so nothing is claimed.
    assert 'class="pagination"' not in region
    assert translate("cat.bulk_scope_page", "tr") not in region


def test_bulk_selection_is_scoped_to_the_page_it_is_labelled_for(demo_config, tmp_path) -> None:
    """The label and the rendered rows must agree about what the buttons reach."""
    from sa_app.api.routers.ui import CATALOG_SPEAKERS_PER_PAGE

    root = tmp_path / "many"
    sample_rate = 16000
    time_axis = np.arange(sample_rate, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220 * time_axis)).astype(np.float32)
    for index in range(CATALOG_SPEAKERS_PER_PAGE + 3):
        folder = root / f"spk{index:03d}"
        folder.mkdir(parents=True)
        sf.write(folder / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Many", "path": str(root), "sourceType": "folder"},
        )
        assert added.status_code == 200
        client.post(
            "/ui/enroll",
            data={"source_id": added.json()["source"]["id"], "selection": "all"},
        )
        page = client.get("/ui/catalog").text
        rows = page.count('name="speaker_ids"')
        region = _catalog_region(page)

    assert rows == CATALOG_SPEAKERS_PER_PAGE, "the table must be bounded, not the whole catalog"
    assert translate("cat.bulk_scope_page", "tr") in region
    assert translate("cat.page_of", "tr", page=1, pages=2) in region


def test_an_out_of_range_page_clamps_to_a_real_one(demo_config, tmp_path) -> None:
    """A stale bookmark must not render an empty table that reads as an empty catalog."""
    root = tmp_path / "clamped"
    with TestClient(create_app(demo_config)) as client:
        _enroll_three(demo_config, client, root)
        page = client.get("/ui/catalog?page=9999").text

    assert "3 konuşmacı" in page
    assert 'name="speaker_ids"' in page


def test_the_swapped_table_is_the_same_markup_the_page_includes(demo_config, tmp_path) -> None:
    """One partial, two callers, so a search result cannot drift from the page.

    The region is included by ``catalog.html`` and returned on its own for the
    live search. Two copies of this markup would be the first place a filter or a
    confirm went missing on one path only.
    """
    from importlib.resources import files

    catalog = files("sa_app.ui.templates").joinpath("catalog.html").read_text(encoding="utf-8")
    assert '{% include "partials/catalog_speakers.html" %}' in catalog
    # The table itself must not be duplicated into the page any more.
    assert catalog.count('id="bulk-speakers-form"') == 0, (
        "the speaker table was copied back into catalog.html"
    )
    region = (
        files("sa_app.ui.templates")
        .joinpath("partials/catalog_speakers.html")
        .read_text(encoding="utf-8")
    )
    assert 'id="catalog-speakers-region"' in region
    assert 'id="bulk-speakers-form"' in region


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


def test_every_destructive_catalog_action_confirms_first(demo_config, tmp_path) -> None:
    """Merging and deleting cannot be undone, so each asks before it fires.

    Source removal has asked since it was first added; the catalog's merge and
    delete actions did not, and a single click there drops audio and removes a
    speaker from the catalog.
    """
    root = tmp_path / "recordings" / "alice"
    root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate * 2, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Catalog recordings", "path": str(root.parent), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source = added.json()["source"]["id"]
        client.post("/ui/enroll", data={"source_id": source, "selection": "all"})

        # The list page carries the row and bulk actions; ?speaker= carries the
        # reference delete, which only renders for a selected speaker.
        page = client.get("/ui/catalog").text + client.get("/ui/catalog?speaker=alice").text

    forms = re.findall(r'<form method="post" action="([^"]*)"(.*?)>', page, re.S)
    destructive = [(action, attrs) for action, attrs in forms if _is_destructive(action)]
    assert destructive, "the catalog rendered no destructive action to check"
    for action, attrs in destructive:
        assert "hx-confirm" in attrs or _is_bulk_delete(action, page), f"{action} does not confirm"


def test_the_duplicate_merge_actions_confirm_first(demo_config) -> None:
    """Both merge paths absorb speakers and move their audio; neither is reversible.

    They render only when the cross-check found candidates, so this reads the
    template rather than staging a catalog that would produce a match.
    """
    from importlib.resources import files

    catalog = files("sa_app.ui.templates").joinpath("catalog.html").read_text(encoding="utf-8")

    merge_forms = re.findall(
        r'<form method="post" action="[^"]*duplicates[^"]*"(.*?)>', catalog, re.S
    )
    assert merge_forms, "the catalog lost its duplicate merge actions"
    for attrs in merge_forms:
        assert "hx-confirm" in attrs, "a duplicate merge does not confirm"


def test_a_failed_duplicate_check_still_renders_the_catalog(demo_config, monkeypatch) -> None:
    """The opt-in cross-check can fail; its missing report must not break the page."""
    from sa_app.api.routers import ui as ui_router

    original = ui_router.build_coherence_report

    def failing_report(*args, **kwargs):
        if kwargs.get("checks") == {"duplicates"}:
            raise RuntimeError("yinelenen arama kullanılamıyor")
        return original(*args, **kwargs)

    monkeypatch.setattr(ui_router, "build_coherence_report", failing_report)

    with TestClient(create_app(demo_config), raise_server_exceptions=False) as client:
        response = client.get("/ui/catalog?duplicates=1")

    assert response.status_code == 200
    assert "yinelenen arama kullanılamıyor" in response.text
    card = re.search(r'<section id="duplicates".*?</section>', response.text, re.S)
    assert card, "the catalog page has no duplicates card"
    assert translate("cat.dup.failed", "tr") in card.group(0)
    assert translate("cat.dup.idle", "tr") not in card.group(0)


def _is_destructive(action: str) -> bool:
    """Whether a catalog form target removes catalog state rather than restoring it."""
    if "/restore" in action:
        return False
    return any(part in action for part in ("/delete", "/bulk", "merge"))


def _is_bulk_delete(action: str, page: str) -> bool:
    """The bulk form restores too, so its confirmation sits on the delete button."""
    if "/bulk" not in action:
        return False
    button = re.search(r'<button[^>]*value="delete"[^>]*>', page)
    return bool(button and "hx-confirm" in button.group(0))


def test_restoring_a_speaker_does_not_confirm(demo_config, tmp_path) -> None:
    """Restore is the opposite of destructive, so it stays one click."""
    root = tmp_path / "recordings" / "alice"
    root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate * 2, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    sf.write(root / "sample.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Catalog recordings", "path": str(root.parent), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source = added.json()["source"]["id"]
        client.post("/ui/enroll", data={"source_id": source, "selection": "all"})
        # Restore only renders for a soft-deleted speaker, so delete it first.
        client.post("/ui/catalog/speakers/alice/delete", follow_redirects=False)
        page = client.get("/ui/catalog?includeInactive=1").text

    restores = re.findall(r'<form method="post" action="[^"]*/restore"[^>]*>', page)
    assert restores, "no restore action was rendered"
    for form in restores:
        assert "hx-confirm" not in form, "a restore action asks for confirmation"


def test_the_record_filter_card_comes_before_the_enrollment_form(demo_config, source_id) -> None:
    """The quick set decides what the run picks up, so it is read before the run.

    It used to render after the enrollment card, which put the controls that shape
    a run below the button that starts it: you had to pass the button to reach
    them.
    """
    with TestClient(create_app(demo_config)) as client:
        page = client.get(f"/ui/enroll?source={source_id}").text

    filters = page.index('id="enroll-filters-region"')
    start = page.index('hx-post="/ui/enroll"')
    assert filters < start, "the filter card renders after the start button"
    # And it still renders at all, once per page.
    assert page.count('id="enroll-filters-region"') == 1


def test_the_analysis_picker_says_when_a_source_is_only_partly_listed(
    demo_config, tmp_path
) -> None:
    """A native select cannot be searched, so a large source is offered in part.

    ``source_audio_choices`` caps the list, and a silently short picker reads as a
    source that holds no other recordings, which is a wrong answer rather than a
    missing one.
    """
    from sa_app.api import workflows

    root = tmp_path / "many"
    root.mkdir(parents=True)
    sample_rate = 16000
    time = np.arange(sample_rate, dtype=np.float32) / sample_rate
    tone = (0.2 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    for index in range(3):
        sf.write(root / f"clip-{index}.wav", tone, sample_rate)

    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Small source", "path": str(root), "sourceType": "folder"},
        )
        assert added.status_code == 200
        source = added.json()["source"]["id"]

        # Below the cap there is nothing to warn about.
        small = client.get(f"/ui/analyze?source={source}").text
        assert translate("ana.first_files", "tr", shown=3, total=3) not in small

        # The cap is read at call time, so lowering it here exercises the real
        # truncation path rather than a stand-in.
        original = workflows.AUDIO_CHOICE_LIMIT
        workflows.AUDIO_CHOICE_LIMIT = 2
        try:
            capped = client.get(f"/ui/analyze?source={source}").text
        finally:
            workflows.AUDIO_CHOICE_LIMIT = original

        assert translate("ana.first_files", "tr", shown=2, total=3) in capped
        assert capped.count("clip-0.wav") >= 1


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
