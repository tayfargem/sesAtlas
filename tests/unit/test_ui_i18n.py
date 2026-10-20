"""The presentation catalogue must stay complete and in sync with its users.

Localisation is presentation-only and server-side, so two failure modes are
worth guarding mechanically:

1. a template or ``app.js`` asks for a key that is not in the catalogue, which
   would render the raw key to the operator;
2. a key exists for Turkish but not English (or vice versa), which would
   silently fall back and leave part of the page in the other language.
"""

import html
import re
from importlib.resources import files
from pathlib import Path

import pytest
from config_factory import updated

from sa_app.api.routers.ui import _ANALYSIS_OPERATIONS, _NAV_ITEMS
from sa_app.ui.i18n import CATALOG, DEFAULT_LOCALE, LOCALES

_TEMPLATES = Path(str(files("sa_app") / "ui" / "templates"))
_TEMPLATE_KEY = re.compile(r"""\bt\(\s*['"]([a-z0-9_.]+)['"]""")
_JS_KEY = re.compile(r"""\bt\(\s*['"]([a-z0-9_.]+)['"]""")


def _template_keys() -> set[str]:
    keys: set[str] = set()
    for path in _TEMPLATES.rglob("*.html"):
        keys |= set(_TEMPLATE_KEY.findall(path.read_text(encoding="utf-8")))
    return keys


def _js_keys() -> set[str]:
    source = (Path(str(files("sa_app") / "ui" / "static" / "app.js"))).read_text(encoding="utf-8")
    return set(_JS_KEY.findall(source))


@pytest.mark.parametrize("locale", LOCALES)
def test_every_catalog_key_is_translated_in_every_locale(locale: str) -> None:
    missing = [key for key, entry in CATALOG.items() if not (entry.get(locale) or "").strip()]
    assert not missing, f"catalog keys with no {locale} text: {missing}"


def test_every_key_used_by_a_template_exists() -> None:
    unknown = sorted(_template_keys() - set(CATALOG))
    assert not unknown, f"templates reference unknown catalogue keys: {unknown}"


def test_every_key_used_by_app_js_exists() -> None:
    unknown = sorted(_js_keys() - set(CATALOG))
    assert not unknown, f"app.js references unknown catalogue keys: {unknown}"


def test_every_side_nav_label_is_translated() -> None:
    """The panel builds its labels from ``label_key``, so the literal scan misses them.

    A missing entry would render the raw key in the operator's navigation, which is
    the failure this module exists to prevent.
    """
    for item in _NAV_ITEMS:
        assert item.label_key in CATALOG, f"side-nav item {item.key} has no label"
        for locale in LOCALES:
            assert (CATALOG[item.label_key].get(locale) or "").strip(), (
                f"{item.label_key} has no {locale} text"
            )


def test_every_analysis_operation_label_is_translated() -> None:
    """The picker labels and help texts come from the router, so the literal scan cannot
    see them."""
    for operation, label_key, help_key in _ANALYSIS_OPERATIONS:
        for key in (label_key, help_key):
            assert key in CATALOG, f"analysis operation {operation} has no entry for {key}"
            for locale in LOCALES:
                assert (CATALOG[key].get(locale) or "").strip(), f"{key} has no {locale} text"


def test_turkish_is_the_source_language() -> None:
    """Turkish is the fallback, so no key may be authored without it."""
    missing = [
        key for key, entry in CATALOG.items() if not (entry.get(DEFAULT_LOCALE) or "").strip()
    ]
    assert not missing, f"catalog keys with no {DEFAULT_LOCALE} text: {missing}"


def test_english_entries_are_actually_english() -> None:
    """A copy-pasted Turkish string is the likeliest authoring mistake."""
    turkish_markers = ("ğ", "ü", "ş", "ı", "İ", "ç", "ö")
    offenders = [
        key
        for key, entry in CATALOG.items()
        if any(marker in (entry.get("en") or "") for marker in turkish_markers)
    ]
    assert not offenders, f"English entries still contain Turkish characters: {offenders}"


def test_switching_locale_changes_the_rendered_page(demo_config) -> None:
    """The shell follows the locale cookie in both directions."""
    from fastapi.testclient import TestClient

    from sa_app.api.app import create_app

    with TestClient(create_app(demo_config)) as client:
        default = client.get("/ui/workspace")
        assert default.status_code == 200
        assert "Kaynaklar" in default.text
        assert '<html lang="tr"' in default.text

        client.get("/ui/lang/en", params={"next": "/ui/workspace"}, follow_redirects=False)
        english = client.get("/ui/workspace")
        assert english.status_code == 200
        assert '<html lang="en"' in english.text
        assert "Sources" in english.text
        assert "Kaynaklar" not in english.text

        client.get("/ui/lang/tr", params={"next": "/ui/workspace"}, follow_redirects=False)
        back = client.get("/ui/workspace")
        assert "Kaynaklar" in back.text


def test_locale_route_refuses_offsite_redirects(tmp_path: Path) -> None:
    """`next` is a same-origin path only; an external target is ignored."""
    from fastapi.testclient import TestClient

    from sa_app.api.app import create_app
    from sa_app.config import load_config

    root = Path(__file__).resolve().parents[2]
    config = load_config(
        root / "config" / "base.yaml",
        ["app.device=cpu", "embedding.provider=fake", "embedding.model=deterministic"],
    )
    config = updated(
        config, paths={"database": tmp_path / "speakers.db", "index": tmp_path / "speakers.faiss"}
    )
    with TestClient(create_app(config)) as client:
        response = client.get(
            "/ui/lang/en", params={"next": "https://example.com/evil"}, follow_redirects=False
        )
        assert response.status_code == 303
        assert response.headers["location"] == "/ui/workspace"

        protocol_relative = client.get(
            "/ui/lang/en", params={"next": "//example.com/evil"}, follow_redirects=False
        )
        assert protocol_relative.headers["location"] == "/ui/workspace"

        backslash_relative = client.get(
            "/ui/lang/en", params={"next": "/\\evil.com"}, follow_redirects=False
        )
        assert backslash_relative.headers["location"] == "/ui/workspace"


def _locale_switch_href(page: str, locale: str = "tr") -> str:
    """The exact URL the browser requests when the operator clicks the switch."""
    match = re.search(rf"""href="(/ui/lang/{locale}\?next=[^"]+)\"""", page)
    assert match is not None, "language switch link missing from the shell"
    return html.unescape(match.group(1))


def test_locale_switch_link_preserves_every_query_parameter(demo_config) -> None:
    """The return URL is embedded escaped, so nothing after the first `&` is lost.

    The page's own query string is spliced into the link's ``?next=``.  Embedded
    raw, every parameter after the first ``&`` is parsed as a sibling of the
    link's query rather than part of the return address and dropped on redirect.
    """
    from fastapi.testclient import TestClient

    from sa_app.api.app import create_app

    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/analyze", params={"operation": "verify", "source": "demo"})
        assert page.status_code == 200

        switched = client.get(_locale_switch_href(page.text), follow_redirects=False)
        assert switched.status_code == 303
        assert switched.headers["location"] == "/ui/analyze?operation=verify&source=demo"


def test_locale_switch_link_has_no_dangling_separator(demo_config) -> None:
    """A page without a query returns to the bare path, not to "path?"."""
    from fastapi.testclient import TestClient

    from sa_app.api.app import create_app

    with TestClient(create_app(demo_config)) as client:
        page = client.get("/ui/workspace")
        assert page.status_code == 200

        switched = client.get(_locale_switch_href(page.text, "en"), follow_redirects=False)
        assert switched.headers["location"] == "/ui/workspace"
