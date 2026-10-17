"""The advanced settings screen must edit the whole configuration schema.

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
    advanced_field_groups,
    iter_advanced_fields,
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
            for metric in METRICS:
                paths |= _schema_paths(profile, f"{path}.{metric}.")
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
        page = client.get("/ui/admin/settings/advanced")

    for key in WITHHELD:
        assert f'name="{key}"' not in page.text
    # It is still a real configuration key, so it stays in the saved document.
    assert demo_config.model_dump(mode="json")["app"]["mode"] == demo_config.app.mode


def test_advanced_form_cannot_change_a_withheld_key(demo_config) -> None:
    """A hand-crafted POST must not reach a key the page does not render."""
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings/advanced",
            data={**_browser_form(demo_config), "action": "apply", "app.mode": "benchmark"},
            follow_redirects=False,
        )
        active = client.get("/v1/config").json()["config"]

    assert response.status_code == 303
    assert active["app"]["mode"] == demo_config.app.mode


def test_advanced_page_renders_every_section_with_a_control(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/admin/settings/advanced")

    assert page.status_code == 200
    for group in advanced_field_groups(demo_config.model_dump(mode="json")):
        assert translate(f"adm.group.{group.key}", "tr") in page.text
        for field in group.fields:
            assert f'name="{field.path}"' in page.text, field.path
    assert "/ui/admin/settings/advanced" in page.text
    assert 'aria-current="page"' in page.text
    # The advanced screen is a plain form: it must work with scripting unavailable.
    assert 'method="post" action="/ui/admin/settings/advanced"' in page.text
    assert 'name="action" value="validate"' in page.text


def test_every_group_title_is_translated_in_every_locale(demo_config) -> None:
    for group in advanced_field_groups(demo_config.model_dump(mode="json")):
        for locale in LOCALES:
            title = translate(f"adm.group.{group.key}", locale)
            assert title and title != f"adm.group.{group.key}"
            assert (CATALOG[f"adm.group.{group.key}"][locale] or "").strip()


def test_unmodified_advanced_form_leaves_the_configuration_untouched(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings/advanced",
            data={**_browser_form(demo_config), "action": "apply"},
            follow_redirects=False,
        )
        active = client.get("/v1/config").json()["config"]

    assert response.status_code == 303
    assert response.headers["location"] == "/ui/admin/settings/advanced?notice=advanced_applied"
    assert active == demo_config.model_dump(mode="json")


def test_advanced_apply_reaches_a_key_the_basic_form_cannot_edit(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings/advanced",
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
            "/ui/admin/settings/advanced",
            data={**_browser_form(demo_config), "action": "validate", "search.top_k": "9"},
            follow_redirects=False,
        )
        active = client.get("/v1/config").json()["config"]
        notice_page = client.get(response.headers["location"])

    assert response.status_code == 303
    assert response.headers["location"] == "/ui/admin/settings/advanced?notice=advanced_validated"
    assert active["search"]["top_k"] == demo_config.search.top_k
    assert translate("notice.advanced_validated", "tr") in notice_page.text


def test_rejected_advanced_form_names_the_key_and_keeps_typed_values(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings/advanced",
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
            "/ui/admin/settings/advanced",
            data={**_browser_form(demo_config), "action": "validate", "search.top_k": "many"},
        )

    assert response.status_code == 422
    assert "search.top_k" in response.text


def test_missing_advanced_key_is_rejected_rather_than_reset(demo_config) -> None:
    form = _browser_form(demo_config)
    form.pop("api.thread_budget")
    with TestClient(create_app(demo_config)) as client:
        response = client.post("/ui/admin/settings/advanced", data={**form, "action": "apply"})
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
            "/ui/admin/settings/advanced",
            data={**_browser_form(demo_config), "action": "save", "api.thread_budget": "2"},
            follow_redirects=False,
        )

    saved = workdir / ".gui-local.json"
    assert response.status_code == 303
    assert response.headers["location"] == "/ui/admin/settings/advanced?notice=advanced_saved"
    persisted = ApplicationConfig.model_validate_json(saved.read_text(encoding="utf-8"))
    assert persisted.api.thread_budget == 2
    assert not list(workdir.glob("*.tmp"))


def test_advanced_page_follows_the_locale_cookie(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        client.cookies.set("sesatlas-lang", "en")
        page = client.get("/ui/admin/settings/advanced")

    assert translate("adm.advanced", "en") in page.text
    assert translate("adm.advanced", "tr") not in page.text
    assert translate("adm.advanced_validate", "en") in page.text


def test_advanced_form_swaps_region_without_full_reload(demo_config) -> None:
    """An HTMX validate swaps the region and shows the notice, with no redirect."""
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings/advanced",
            data={**_browser_form(demo_config), "action": "validate", "search.top_k": "9"},
            headers={"HX-Request": "true"},
        )

    assert response.status_code == 200
    assert 'id="admin-advanced-region"' in response.text
    assert translate("notice.advanced_validated", "tr") in response.text
    # It is a partial, not a whole document.
    assert "<html" not in response.text


def test_rejected_advanced_form_swaps_region_and_keeps_typed_values(demo_config) -> None:
    with TestClient(create_app(demo_config)) as client:
        response = client.post(
            "/ui/admin/settings/advanced",
            data={**_browser_form(demo_config), "action": "apply", "search.top_k": "0"},
            headers={"HX-Request": "true"},
        )

    assert response.status_code == 422
    assert 'id="admin-advanced-region"' in response.text
    assert 'id="search-top_k" name="search.top_k" type="number" step="1" min="1" value="0"' in (
        response.text
    )
