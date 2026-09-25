"""Retirement coverage for the server-rendered operator UI."""

from fastapi.testclient import TestClient

import speaker_recognition.ui as ui_package
from speaker_recognition.api.app import create_app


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


def test_ui_package_has_no_legacy_presentation_constants():
    assert not hasattr(ui_package, "WORKSPACE_UI_HTML")
    assert not hasattr(ui_package, "CONFIG_UI_HTML")
    assert not hasattr(ui_package, "DASHBOARD_UI_HTML")
