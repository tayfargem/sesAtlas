"""The admin settings screen must edit the whole configuration schema.

The page is generated from `ApplicationConfig`, which is the property that makes it
trustworthy: a key an administrator cannot reach is a key the page has dropped. The
first test walks the schema independently and fails when the two disagree, so
adding a configuration key without a matching form field is a test failure rather
than a silent gap.
"""

from types import UnionType
from typing import Any, Union, get_args, get_origin

from fastapi.testclient import TestClient
from pydantic import BaseModel

from sa_app.api.app import create_app
from sa_app.config.assembly import ApplicationConfig
from sa_app.ui.advanced_settings import (
    NOT_EDITABLE,
    PINNED,
    iter_advanced_fields,
    settings_form,
)
from sa_app.ui.i18n import CATALOG, LOCALES, translate

#: The metrics the three calibration/decision sections are keyed by. Their schema
#: validators require exactly this set, so it is part of the contract the page shows.
METRICS = ("cosine", "l2", "hamming", "hybrid")


def _schema_paths(model: type[BaseModel] = ApplicationConfig, prefix: str = "") -> set[str]:
    """Every configuration key the schema declares, derived without the form module."""
    paths: set[str] = set()
    for name, info in model.model_fields.items():
        path = f"{prefix}{name}"
        annotation = info.annotation
        if get_origin(annotation) in {Union, UnionType}:
            members = [item for item in get_args(annotation) if item is not type(None)]
            if len(members) == 1:
                annotation = members[0]
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            paths |= _schema_paths(annotation, f"{path}.")
        elif get_origin(annotation) is dict:
            profile = get_args(annotation)[1]
            if isinstance(profile, type) and issubclass(profile, BaseModel):
                metrics = (
                    ("cosine", "hamming", "hybrid")
                    if path.startswith("search.score_calibration")
                    else METRICS
                )
                for metric in metrics:
                    paths |= _schema_paths(profile, f"{path}.{metric}.")
            else:
                for key in getattr(model(), name, None) or {}:
                    paths.add(f"{path}.{key}")
        else:
            paths.add(path)
    return paths


def _browser_form(config: ApplicationConfig) -> dict[str, Any]:
    """The payload a browser submits: every control, but only ticked checkboxes."""
    form: dict[str, Any] = {}
    for field in iter_advanced_fields(config.model_dump(mode="json")):
        if field.kind == "checkbox":
            if field.checked:
                form[field.path] = "1"
        else:
            form[field.path] = field.value
    return form


#: Keys the schema declares that the form withholds, with the reason for each. Written
#: out here rather than read from the module so that adding an exception there without
#: recording why it is safe fails this test.
WITHHELD = {
    "app.mode": "no code path reads it; every module is served at once, so a mode "
    "dropdown would be a switch that changes nothing",
    "logging.save_intermediate_results": "deprecated and inert: nothing in the "
    "application reads it; the section survives only so saved configurations load",
    "logging.save_embeddings": "deprecated and inert: nothing in the application "
    "reads it; the section survives only so saved configurations load",
    "enrollment.store_reference_audio": "deprecated and inert: enrolment plays "
    "references from their original source file instead of copying audio, so the "
    "switch would offer a control that changes nothing; it survives only so saved "
    "configurations load",
    "speaker_management.dedup_metric": "a dead control: the duplicate scan always "
    "scores with search.metric, because duplicate_score_threshold and "
    "suggestion_score_threshold are single values rather than per-metric profiles, so "
    "another metric's scale would compare them against the wrong distribution; it "
    "survives only so saved configurations load",
}


def test_advanced_form_offers_every_configuration_key(demo_config) -> None:
    rendered = {field.path for field in iter_advanced_fields(demo_config.model_dump(mode="json"))}

    assert rendered == _schema_paths() - set(WITHHELD)


def test_every_withheld_key_is_declared_in_the_module() -> None:
    assert set(NOT_EDITABLE) == set(WITHHELD)
    assert all(reason.strip() for reason in WITHHELD.values())


def test_advanced_page_does_not_offer_a_withheld_key(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/admin/settings")

    for key in WITHHELD:
        assert f'name="{key}"' not in page.text
    # It is still a real configuration key, so it stays in the saved document.
    assert demo_config.model_dump(mode="json")["app"]["mode"] == demo_config.app.mode


def test_retired_advanced_tab_redirects_and_keeps_the_filter(demo_config) -> None:
    """The advanced tab is gone; its URL redirects to the one settings page and
    carries an active filter along so a bookmarked search keeps working."""
    with TestClient(create_app(demo_config)) as client:
        plain = client.get("/ui/admin/settings/advanced", follow_redirects=False)
        filtered = client.get("/ui/admin/settings/advanced?filter=faiss", follow_redirects=False)

    assert plain.status_code == 307
    assert plain.headers["location"] == "/ui/admin/settings"
    assert filtered.status_code == 307
    assert filtered.headers["location"] == "/ui/admin/settings?filter=faiss"


def test_advanced_form_cannot_change_a_withheld_key(demo_config) -> None:
    """A hand-crafted POST must not reach a key the page does not render."""
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings",
            data={**_browser_form(demo_config), "action": "apply", "app.mode": "benchmark"},
            follow_redirects=False,
        )
        active = client.get("/v1/config").json()["config"]

    assert response.status_code == 303
    assert active["app"]["mode"] == demo_config.app.mode


def test_settings_page_renders_promoted_tier_and_every_section(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/admin/settings")

    assert page.status_code == 200
    form = settings_form(demo_config.model_dump(mode="json"))
    # The promoted tier renders open at the top, in PINNED order.
    for field in form.pinned:
        assert f'name="{field.path}"' in page.text, field.path
    for group in form.groups:
        assert translate(f"adm.group.{group.key}", "tr") in page.text
        for field in group.fields:
            assert f'name="{field.path}"' in page.text, field.path
    assert 'aria-current="page"' in page.text
    # The page is a plain form: it must work with scripting unavailable.
    assert 'method="post" action="/ui/admin/settings"' in page.text
    assert 'name="action" value="validate"' in page.text
    # The filter is a GET form of its own, so it cannot discard an unsubmitted edit.
    assert 'method="get" action="/ui/admin/settings"' in page.text


def test_every_group_title_is_translated_in_every_locale(demo_config) -> None:
    for group in settings_form(demo_config.model_dump(mode="json")).groups:
        for locale in LOCALES:
            title = translate(f"adm.group.{group.key}", locale)
            assert title and title != f"adm.group.{group.key}"
            assert (CATALOG[f"adm.group.{group.key}"][locale] or "").strip()


def test_filter_narrows_the_page_to_matching_keys(demo_config) -> None:
    """The filter is server-side: the narrowed page shows only matching keys and
    says how many of the total it holds, so a narrow result is distinguishable
    from an empty one."""
    dumped = demo_config.model_dump(mode="json")
    expected = settings_form(dumped, needle="faiss")
    assert expected.filtering
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/admin/settings?filter=faiss")

    assert page.status_code == 200
    assert 'name="search.faiss.nprobe"' in page.text
    assert 'name="api.thread_budget"' not in page.text
    assert (
        translate("adm.filter_result", "tr", shown=expected.shown, total=expected.total)
        in page.text
    )


def test_filter_without_a_match_says_so(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/admin/settings?filter=nonexistent-key")

    assert page.status_code == 200
    assert translate("adm.filter_no_match", "tr") in page.text


def _rendered_paths(dumped: dict[str, Any], needle: str) -> list[str]:
    form = settings_form(dumped, needle=needle)
    return [field.path for field in form.pinned] + [
        field.path for group in form.groups for field in group.fields
    ]


def test_filtered_form_applies_only_the_matching_key(demo_config) -> None:
    """A filtered page posts only its controls, and that submit changes only them."""
    failing = demo_config.model_copy(
        update={"search": demo_config.search.model_copy(update={"on_mismatch": "fail"})}
    )
    dumped = failing.model_dump(mode="json")
    rendered = _rendered_paths(dumped, "on_mismatch")
    assert rendered == ["search.on_mismatch"]

    with TestClient(create_app(failing)) as client:
        page = client.get("/ui/admin/settings?filter=on_mismatch")
        assert 'name="_rendered" value="search.on_mismatch"' in page.text
        assert 'name="filter" value="on_mismatch"' in page.text
        assert 'action="/ui/admin/settings?filter=on_mismatch"' in page.text
        assert 'hx-post="/ui/admin/settings?filter=on_mismatch"' in page.text
        response = client.post(
            "/ui/admin/settings",
            data={
                "action": "apply",
                "filter": "on_mismatch",
                "_rendered": rendered,
                "search.on_mismatch": "rebuild",
            },
            follow_redirects=False,
        )
        active = client.get("/v1/config").json()["config"]

    assert response.status_code == 303
    assert response.headers["location"].endswith("&filter=on_mismatch")
    expected = {**dumped, "search": {**dumped["search"], "on_mismatch": "rebuild"}}
    assert active == expected


def test_filtered_form_can_untick_a_rendered_checkbox(demo_config) -> None:
    """An absent checkbox is false only when its control was actually on the page."""
    dumped = demo_config.model_dump(mode="json")
    rendered = _rendered_paths(dumped, "vad.enabled")
    assert rendered == ["vad.enabled"]

    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings",
            data={"action": "apply", "filter": "vad.enabled", "_rendered": rendered},
            follow_redirects=False,
        )
        active = client.get("/v1/config").json()["config"]

    assert response.status_code == 303
    expected = {**dumped, "vad": {**dumped["vad"], "enabled": False}}
    assert active == expected


def test_promoted_keys_do_not_render_twice(demo_config) -> None:
    """A pinned key appears once on the page: in the promoted tier, not again in
    its section group."""
    dumped = demo_config.model_dump(mode="json")
    form = settings_form(dumped)
    every_path = {field.path for field in iter_advanced_fields(dumped)}
    assert {field.path for field in form.pinned} == set(PINNED) & every_path
    pinned = {field.path for field in form.pinned}
    for group in form.groups:
        assert not pinned & {field.path for field in group.fields}


def test_unmodified_advanced_form_leaves_the_configuration_untouched(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings",
            data={**_browser_form(demo_config), "action": "apply"},
            follow_redirects=False,
        )
        active = client.get("/v1/config").json()["config"]

    assert response.status_code == 303
    assert response.headers["location"] == "/ui/admin/settings?notice=advanced_applied&changed=0"
    assert active == demo_config.model_dump(mode="json")


def test_settings_apply_reaches_deep_schema_keys(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings",
            data={
                **_browser_form(demo_config),
                "action": "apply",
                "search.faiss.nprobe": "24",
                "api.thread_budget": "3",
                "vad.robustness.retry_thresholds": "0.5, 0.35",
                "enrollment.gsm_extract_roles": "müşteri, temsilci",
            },
            follow_redirects=False,
        )
        active = client.get("/v1/config").json()["config"]

    assert response.status_code == 303
    assert active["search"]["faiss"]["nprobe"] == 24
    assert active["api"]["thread_budget"] == 3
    assert active["vad"]["robustness"]["retry_thresholds"] == [0.5, 0.35]
    assert active["enrollment"]["gsm_extract_roles"] == ["müşteri", "temsilci"]


def test_advanced_validate_reports_success_without_touching_the_runtime(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings",
            data={**_browser_form(demo_config), "action": "validate", "search.top_k": "9"},
            follow_redirects=False,
        )
        active = client.get("/v1/config").json()["config"]
        notice_page = client.get(response.headers["location"])

    assert response.status_code == 303
    assert response.headers["location"] == "/ui/admin/settings?notice=advanced_validated&changed=1"
    assert active["search"]["top_k"] == demo_config.search.top_k
    # The notice reports the size of the edit: one key would change.
    assert translate("notice.advanced_validated", "tr", changed=1) in notice_page.text


def test_rejected_advanced_form_names_the_key_and_keeps_typed_values(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings",
            data={
                **_browser_form(demo_config),
                "action": "apply",
                "search.top_k": "0",
                "enrollment.min_total_speech_seconds": "42",
            },
        )
        active = client.get("/v1/config").json()["config"]

    assert response.status_code == 422
    assert "search.top_k" in response.text
    assert 'id="search-top_k" name="search.top_k" type="number" step="1" min="1" value="0"' in (
        response.text
    )
    assert 'name="enrollment.min_total_speech_seconds"' in response.text
    assert 'value="42.0"' in response.text
    assert active == demo_config.model_dump(mode="json")


def test_unparsable_advanced_value_is_reported_against_its_key(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings",
            data={**_browser_form(demo_config), "action": "validate", "search.top_k": "many"},
        )

    assert response.status_code == 422
    assert "search.top_k" in response.text


def test_missing_advanced_key_is_rejected_rather_than_reset(demo_config) -> None:
    form = _browser_form(demo_config)
    form.pop("api.thread_budget")
    with TestClient(create_app(demo_config)) as client:
        response = client.post("/ui/admin/settings", data={**form, "action": "apply"})
        active = client.get("/v1/config").json()["config"]

    assert response.status_code == 422
    assert "api.thread_budget" in response.text
    assert active == demo_config.model_dump(mode="json")


def test_advanced_save_writes_the_local_gui_state_file(demo_config, tmp_path, monkeypatch) -> None:
    workdir = tmp_path / "runtime"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings",
            data={**_browser_form(demo_config), "action": "save", "api.thread_budget": "2"},
            follow_redirects=False,
        )

    saved = workdir / ".gui-local.json"
    assert response.status_code == 303
    assert response.headers["location"] == "/ui/admin/settings?notice=advanced_saved&changed=1"
    persisted = ApplicationConfig.model_validate_json(saved.read_text(encoding="utf-8"))
    assert persisted.api.thread_budget == 2
    assert not list(workdir.glob("*.tmp"))


def test_settings_page_follows_the_locale_cookie(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        client.cookies.set("sesatlas-lang", "en")
        page = client.get("/ui/admin/settings")

    assert translate("adm.settings_title", "en") in page.text
    assert translate("adm.settings_title", "tr") not in page.text
    assert translate("adm.advanced_validate", "en") in page.text


def test_advanced_form_swaps_region_without_full_reload(demo_config) -> None:
    """An HTMX validate swaps the region and shows the notice, with no redirect."""
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings",
            data={**_browser_form(demo_config), "action": "validate", "search.top_k": "9"},
            headers={"HX-Request": "true"},
        )

    assert response.status_code == 200
    assert 'id="admin-settings-region"' in response.text
    assert translate("notice.advanced_validated", "tr", changed=1) in response.text
    # It is a partial, not a whole document.
    assert "<html" not in response.text


def test_rejected_advanced_form_swaps_region_and_keeps_typed_values(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings",
            data={**_browser_form(demo_config), "action": "apply", "search.top_k": "0"},
            headers={"HX-Request": "true"},
        )

    assert response.status_code == 422
    assert 'id="admin-settings-region"' in response.text
    assert 'id="search-top_k" name="search.top_k" type="number" step="1" min="1" value="0"' in (
        response.text
    )
