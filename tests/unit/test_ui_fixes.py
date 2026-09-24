"""Regression guards for the UIfix.md B1/B2/B3 fixes.

Deterministic string-level assertions over the inline HTML/JS builders so the
regressions stay untestable only when the markup itself moves.
"""

import re

from speaker_recognition.ui.enrollment import ENROLLMENT_WIDGET_HTML, ENROLLMENT_WIDGET_JS
from speaker_recognition.ui.library import _CATALOG_HTML, _CATALOG_JS
from speaker_recognition.ui.theme import THEME_CSS, THEME_JS
from speaker_recognition.ui.tools import TOOLS_JS, TOOLS_MAIN_HTML
from speaker_recognition.ui.workspace import _WORKSPACE_JS, WORKSPACE_UI_HTML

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
    # The batch field is hidden only while the inventory is idle and the user has
    # not asked for a manual selection, so the scanning, ready and error states
    # all reveal it and the error state keeps its retry control.
    assert "!selectable&&inventoryState==='idle'" in ENROLLMENT_WIDGET_JS
    assert 'id="en-retryInventory"' in ENROLLMENT_WIDGET_JS


# --- Record tab: meaningful mode name and self-loading source inventory ------


def test_register_mode_has_a_meaningful_name() -> None:
    # "Kayıt Kaydet" read as a duplicate of "Konuşmacı Kaydet"; the third mode is
    # named after what it does: diarize one recording into many speakers.
    assert "Çok Konuşmacılı Kayıt" in ENROLLMENT_WIDGET_HTML
    assert "Kayıt Kaydet" not in ENROLLMENT_WIDGET_HTML
    assert "title:'Çok konuşmacılı kayıt'" in ENROLLMENT_WIDGET_JS
    assert "button:'Konuşmacıları Kaydet'" in ENROLLMENT_WIDGET_JS
    # The other two modes are untouched.
    assert "<strong>Konuşmacı Kaydet</strong>" in ENROLLMENT_WIDGET_HTML
    assert "<strong>Toplu Kayıt</strong>" in ENROLLMENT_WIDGET_HTML


def test_registered_source_inventory_loads_without_a_change_event() -> None:
    # The data-source select is pre-populated, so the inventory must be requested
    # when the form enters the source flow instead of waiting for a change event.
    assert "sourceId!==loadedSourceId" in ENROLLMENT_WIDGET_JS
    assert "function bulkPending()" in ENROLLMENT_WIDGET_JS
    # An unresolved inventory is reported as scanning, never as a confident zero.
    assert "Envanter taranıyor…" in ENROLLMENT_WIDGET_JS
    # Outside "Listeden seç" the rows are a read-only overview.
    assert "const selectable=$('en-batchSelection').value==='selected';" in ENROLLMENT_WIDGET_JS
    assert 'id="en-speakerActions"' in ENROLLMENT_WIDGET_HTML


# --- B3: catalog has no inline handlers and exposes a driver object -----------


def test_catalog_html_has_no_inline_event_handlers() -> None:
    assert not _INLINE_EVENT_RE.search(_CATALOG_HTML)


def test_catalog_js_exposes_window_driver() -> None:
    assert "window.sesatlasCatalog=" in _CATALOG_JS
    assert "onSearch" in _CATALOG_JS


def test_workspace_refreshes_catalog_through_driver() -> None:
    assert "sesatlasCatalog.load()" in _WORKSPACE_JS
    assert "window.load" not in _WORKSPACE_JS


# --- 3.2: client-side audio precheck ------------------------------------------


def test_enrollment_prechecks_audio_before_upload() -> None:
    # Duration comes from the browser decoder and the verdict is cached per file.
    assert "decodeAudioData" in ENROLLMENT_WIDGET_JS
    assert "const checkKey=file=>" in ENROLLMENT_WIDGET_JS
    assert "const fileChecks=new Map();" in ENROLLMENT_WIDGET_JS
    # Limits come from the live config, not hard-coded numbers.
    assert "min_file_duration_seconds" in ENROLLMENT_WIDGET_JS
    assert "max_duration_seconds" in ENROLLMENT_WIDGET_JS
    # A stale decode pass must not overwrite a newer selection.
    assert "precheckToken" in ENROLLMENT_WIDGET_JS
    # The rejected count is surfaced instead of silently dropping the file.
    assert "süre sınırı nedeniyle elendi" in ENROLLMENT_WIDGET_JS
    assert "file-dur" in ENROLLMENT_WIDGET_JS
    # Mode switches clear the cache so a new selection is re-checked.
    assert "fileChecks.clear()" in ENROLLMENT_WIDGET_JS


# --- 3.3: batch retry-failed and column filter --------------------------------


def test_batch_results_offer_retry_failed_and_column_filter() -> None:
    assert 'id="retryFailed"' in TOOLS_MAIN_HTML
    assert 'id="batchFilter"' in TOOLS_MAIN_HTML
    # Retry only appears when failed rows can actually be re-addressed.
    assert (
        "$('retryFailed').hidden=!(failed.length&&(retryFiles.length||retryPaths.length))"
        in TOOLS_JS
    )
    assert "batchRows.filter(row=>row.status!=='COMPLETED')" in TOOLS_JS
    # The retry reuses the same request builder as a normal run.
    assert "runBatch(retryFiles,retryPaths" in TOOLS_JS
    assert "function buildBatchPost(files,paths,speakerId)" in TOOLS_JS
    # Column filter narrows rows across file, summary and error text.
    assert "function batchRowText(row)" in TOOLS_JS
    assert "Eşleşen satır yok." in TOOLS_JS


# --- 3.9: accessibility sweep ------------------------------------------------


def test_nested_tabpanel_roles_are_removed() -> None:
    """Inner panels must not repeat role=tabpanel inside the workspace tabpanel."""
    assert '<section class="card" role="tabpanel" id="workFormPanel"' not in TOOLS_MAIN_HTML
    assert 'id="workFormPanel"' in TOOLS_MAIN_HTML
    assert '<div role="tabpanel" id="en-workFormPanel"' not in WORKSPACE_UI_HTML
    # The outer workspace panels keep their role.
    assert 'role="tabpanel" aria-labelledby="libtab-analysis"' in WORKSPACE_UI_HTML


def test_catalog_restores_focus_after_rename_and_merge() -> None:
    assert "function focusAction(action,id)" in _CATALOG_JS
    # Cancelling a rename returns focus to that row's rename button.
    assert "renaming=null;render();focusAction('start-rename',id)" in _CATALOG_JS
    # Closing the merge panel returns focus to its toggle.
    assert "else focusAction('toggle-merge')" in _CATALOG_JS
    # Opening the merge panel moves focus inside it.
    assert "fillMergeSelects();$('mergeSource').focus()" in _CATALOG_JS


def test_player_muted_fallback_matches_theme_token() -> None:
    """Fallback muted colour must clear WCAG AA on the dark background."""
    from speaker_recognition.ui.audio_player import _PLAYER_CSS

    assert "#9fb0c5" not in _PLAYER_CSS
    assert "var(--muted,#a9b9cc)" in _PLAYER_CSS


def test_shared_design_tokens_and_language_api_are_served() -> None:
    assert "--space-1:4px" in THEME_CSS
    assert "--space-8:40px" in THEME_CSS
    assert "--radius-card:12px" in THEME_CSS
    assert "--control-lg:44px" in THEME_CSS
    assert "window.sesatlasI18n" in THEME_JS
    assert "setLocale" in THEME_JS
    assert "sesatlas-language" in THEME_JS


def test_workspace_language_switch_stays_presentation_only() -> None:
    assert 'id="globalLanguage"' in THEME_JS
    assert 'id="languageSelect"' in WORKSPACE_UI_HTML
    assert "sesatlas:locale" in WORKSPACE_UI_HTML
