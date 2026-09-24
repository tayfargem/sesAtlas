"""Regression guards for the UIfix.md B1/B2/B3 fixes.

Deterministic string-level assertions over the inline HTML/JS builders so the
regressions stay untestable only when the markup itself moves.
"""

import re

from speaker_recognition.ui.enrollment import ENROLLMENT_WIDGET_HTML, ENROLLMENT_WIDGET_JS
from speaker_recognition.ui.library import _CATALOG_HTML, _CATALOG_JS
from speaker_recognition.ui.workspace import _WORKSPACE_JS

_INLINE_EVENT_RE = re.compile(r"\son(click|change|input)=")


# --- B1: distinct bulk counter id -------------------------------------------

def test_enrollment_bulk_counter_uses_distinct_id() -> None:
    # HTML has exactly one speaker-count element and a dedicated bulk counter.
    assert ENROLLMENT_WIDGET_HTML.count('id="en-speakerCount"') == 1
    assert 'id="en-inventoryCount"' in ENROLLMENT_WIDGET_HTML
    # The bulk counter is driven from the JS.
    assert "$('en-inventoryCount')" in ENROLLMENT_WIDGET_JS


# --- B2: error state reveals the batch field ---------------------------------

def test_enrollment_error_state_reveals_batch_field() -> None:
    assert "inventoryState!=='error'" in ENROLLMENT_WIDGET_JS
    assert 'id="en-retryInventory"' in ENROLLMENT_WIDGET_JS


# --- B3: catalog has no inline handlers and exposes a driver object -----------

def test_catalog_html_has_no_inline_event_handlers() -> None:
    assert not _INLINE_EVENT_RE.search(_CATALOG_HTML)


def test_catalog_js_exposes_window_driver() -> None:
    assert "window.sesatlasCatalog=" in _CATALOG_JS
    assert "onSearch" in _CATALOG_JS


def test_workspace_refreshes_catalog_through_driver() -> None:
    assert "sesatlasCatalog.load()" in _WORKSPACE_JS
    assert "window.load" not in _WORKSPACE_JS