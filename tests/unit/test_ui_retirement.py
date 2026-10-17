"""Retirement coverage for the server-rendered operator UI."""

from fastapi.testclient import TestClient

import sa_app.ui as ui_package
from sa_app.api.app import create_app


def test_legacy_pages_redirect_to_replacement_ui(demo_config):
    with TestClient(create_app(demo_config)) as client:
        redirects = {
            "/ui/settings": "/ui/admin/settings",
            "/ui/architecture": "/ui/admin/system",
            "/ui/dashboard": "/ui/workspace",
            "/ui/benchmark-details?run=run-1": "/ui/admin/benchmarks?run=run-1",
        }
        for legacy, target in redirects.items():
            response = client.get(legacy, follow_redirects=False)
            assert response.status_code == 307, legacy
            assert response.headers["location"] == target, legacy


def test_legacy_asset_urls_redirect_to_packaged_assets(demo_config):
    with TestClient(create_app(demo_config)) as client:
        css_routes = (
            "/ui/workspace.css",
            "/ui/theme.css",
            "/ui/base.css",
            "/ui/library.css",
            "/ui/tools.css",
        )
        for path in css_routes:
            response = client.get(path, follow_redirects=False)
            assert response.status_code == 307, path
            assert response.headers["location"] == "/ui/assets/app.css"

        for path in ("/ui/theme.js", "/ui/shared.js"):
            response = client.get(path, follow_redirects=False)
            assert response.status_code == 307, path
            assert response.headers["location"] == "/ui/assets/app.js"


def test_replacement_admin_pages_and_assets_render(demo_config):
    with TestClient(create_app(demo_config)) as client:
        for path, marker in (
            ("/ui/admin/settings", "Ayarlar"),
            ("/ui/admin/system", "Sistem durumu"),
            ("/ui/admin/benchmarks", "Benchmark geçmişi"),
        ):
            response = client.get(path)
            assert response.status_code == 200, path
            assert marker in response.text

        css = client.get("/ui/assets/app.css")
        javascript = client.get("/ui/assets/app.js")
        assert css.status_code == 200
        assert javascript.status_code == 200
        assert "bindSourcePicker" in javascript.text


def test_every_button_variant_is_styled_for_real_buttons_not_only_anchors():
    """`<button>` and `<a class="button">` must look the same.

    Pico styles `<button>` itself and does not style an anchor as a button, so the
    project styles the anchor in `a.button`. When only that selector existed, every
    real `<button class="button secondary">` fell back to Pico's full-width primary
    block: the bulk toolbar rendered "Sil" as a full-width red bar over a full-width
    blue "Geri al". A submit button in the templates is therefore styled here, and
    the destructive variant has to outrank it so "Sil" stays red.
    """
    from importlib.resources import files

    css = files("sa_app").joinpath("ui/static/app.css").read_text(encoding="utf-8")

    assert "button.button" in css, "no rule styles a real <button class='button'>"
    assert "button.button.secondary" in css, "the secondary variant is missing for <button>"
    # Danger must win on specificity: `button[type="submit"].button` carries an extra
    # attribute selector and would otherwise repaint the destructive button.
    danger = css[css.index(".button.danger") : css.index(".button.danger") + 400]
    assert 'button[type="submit"].button.danger' in danger, (
        "the destructive variant must outrank button[type=submit].button"
    )
    # The flex toolbars need the same auto-width the button rows already had, or the
    # buttons inside them stretch across the whole bar.
    assert ".bulk-toolbar .button" in css
    assert ".catalog-toolbar .button" in css


def test_ui_package_has_no_legacy_presentation_constants():
    assert not hasattr(ui_package, "WORKSPACE_UI_HTML")
    assert not hasattr(ui_package, "CONFIG_UI_HTML")
    assert not hasattr(ui_package, "DASHBOARD_UI_HTML")
