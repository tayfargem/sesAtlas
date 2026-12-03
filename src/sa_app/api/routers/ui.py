"""Server-rendered operator UI routes.

Every screen the operator sees is rendered here from packaged Jinja templates,
against the same application services the v1 JSON routers reach through
``app.state``. The templates are the single source of truth for markup: each
page renders fully without JavaScript, and the enhancements in
``static/app.js`` only re-render or extend what the server already sent.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote, quote_plus, urlencode, urlsplit

from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Query, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as StarletteUploadFile

from sa_app import __version__
from sa_app.api.analysis import ANALYSIS_OPERATIONS, operation_reads_field
from sa_app.api.benchmark_runs import (
    execute_benchmark,
    list_benchmark_datasets,
    resolve_benchmark_manifest,
    run_builtin_smoke_benchmark,
)
from sa_app.api.helpers import ensure_allowed_data_path
from sa_app.api.inference_executor import InferenceRequest
from sa_app.api.job_configs import (
    RERUNNABLE_KINDS,
    AnalyzeJobConfig,
    ApiBenchmarkConfig,
    ApiDataSourceEnrollConfig,
    ApiJobConfig,
    ApiProcessFileConfig,
    BenchmarkJobConfig,
    EnrollJobConfig,
    parse_api_job_config,
    parse_job_config,
    ui_card_actions,
    ui_form_config,
)
from sa_app.api.jobs import JobBusyError, JobLimitError
from sa_app.api.reruns import prepare_api_rerun
from sa_app.api.runtime import execute_request, run_inference, with_playback
from sa_app.api.serializers import serialize, serialize_profile, serialize_reference
from sa_app.api.source_inventory import available_data_sources, directory_entries
from sa_app.api.workflows import (
    analyze_data_source_file,
    safe_ui_result,
    source_audio_choices,
)
from sa_app.application.benchmark_sampling import validate_scope
from sa_app.audio_duration import DurationProbe
from sa_app.audio_import import ImportRejectedError, fetch_url, import_item_name, stage_upload
from sa_app.benchmark import (
    list_benchmark_runs,
    list_deleted_benchmark_runs,
    load_benchmark_run,
)
from sa_app.config import save_local_config
from sa_app.config.assembly import ApplicationConfig
from sa_app.data_source_analysis import (
    RecordingMeasures,
    collect_recording_measures,
    evaluate_registration_thresholds,
    list_subfolders,
    normalize_subpath,
    summarize_recording_distributions,
)
from sa_app.data_sources import database_inventory
from sa_app.record_filters import RecordFilters, filters_from_record
from sa_app.ui.advanced_settings import merge_advanced_form, settings_form
from sa_app.ui.i18n import (
    LOCALE_COOKIE,
    LOCALE_LABELS,
    LOCALES,
    js_strings,
    normalise_locale,
    resolve_locale,
    translate,
    translator,
)
from sa_core.audio import create_transcoder
from sa_core.exceptions import (
    EnrollmentValidationError,
    InvalidAudioError,
    ModelUnavailableError,
    SpeakerNotFoundError,
    SpeakerRecognitionError,
    SynthesisBusyError,
)
from sa_core.media.download import DownloadRejectedError
from sa_speaker.config import compute_fingerprint, extract_extraction_config
from sa_speaker.enrollment.coherence import build_coherence_report, extraction_config_diff
from sa_speaker.enrollment.dedup import DuplicateCluster, detect_duplicates, merge_cluster

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
UI_ROOT = PACKAGE_ROOT / "ui"
STATIC_DIR = UI_ROOT / "static"
TEMPLATE_DIR = UI_ROOT / "templates"
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))

# The wheel build includes this rendition of the canonical logo. Keep it in
# sync with assets/logo/sesAtlas.jpeg.
PROJECT_LOGO = Path(str(files("sa_app").joinpath("_assets", "sesAtlas.jpeg")))

router = APIRouter(include_in_schema=False)

# The old workspace used a single page with five peer tabs. Keep its public
# query links working while the new path-based routes take over.
_LEGACY_TABS = {
    "sources": "/ui/sources",
    "register": "/ui/enroll",
    "analysis": "/ui/analyze",
    "catalog": "/ui/catalog",
    "coherence": "/ui/catalog#integrity",
}


@dataclass(frozen=True)
class NavItem:
    """One destination in the operator shell's left panel.

    The inventory lives in the router rather than in ``base.html`` so the panel and
    the routes cannot drift: the template renders what the router hands it, ``key``
    is what a page passes as ``active_page`` to be highlighted, and a link to a
    route that no longer exists fails the shell test instead of 404-ing an operator.
    """

    key: str
    href: str
    label_key: str
    icon: str


#: Every screen the operator can reach, in panel order. Transcription and Emotion
#: are not separate pages: they are operations of the analysis form, so they
#: deep-link into it with the operation preselected. That is also why their ``key``
#: is not ``analyze`` — the panel highlights the function that was asked for, not
#: the screen that happens to host it.
_NAV_ITEMS = (
    NavItem("workspace", "/ui/workspace", "shell.nav.workspace", "dashboard"),
    NavItem("sources", "/ui/sources", "shell.nav.sources", "folder"),
    NavItem("enroll", "/ui/enroll", "shell.nav.enroll", "person"),
    NavItem("analyze", "/ui/analyze", "shell.nav.analyze", "waveform"),
    NavItem("stt", "/ui/analyze?operation=transcribe", "shell.nav.stt", "captions"),
    NavItem("tts", "/ui/tts", "shell.nav.tts", "sound"),
    NavItem("emotion", "/ui/analyze?operation=emotion", "shell.nav.emotion", "smiley"),
    NavItem("source-analysis", "/ui/source-analysis", "shell.nav.source_analysis", "chart"),
    NavItem("jobs", "/ui/jobs", "shell.nav.jobs", "queue"),
    NavItem("catalog", "/ui/catalog", "shell.nav.catalog", "people"),
    NavItem("benchmark", "/ui/admin/benchmarks", "shell.nav.benchmark", "gauge"),
    NavItem("admin", "/ui/admin/settings", "shell.nav.admin", "sliders"),
)

#: Operations the analysis form offers, as ``(name, label_key, help_key)`` in
#: display order. The panel deep-links two of them, so this tuple is the single
#: statement of which operation names exist: a deep link to an operation the form
#: does not offer would preselect nothing and then submit the default instead.
#: The label and help keys live here rather than being composed in the template
#: so that ``test_ui_i18n`` can check them — its scan only sees literal keys,
#: and a composed one would render raw.
_ANALYSIS_OPERATIONS = (
    ("identify", "ana.op.identify", "ana.op.identify.help"),
    ("verify", "ana.op.verify", "ana.op.verify.help"),
    ("process", "ana.op.process", "ana.op.process.help"),
    ("emotion", "ana.op.emotion", "ana.op.emotion.help"),
    ("transcribe", "ana.op.transcribe", "ana.op.transcribe.help"),
)

#: Which panel entry an analysis operation belongs to, so arriving through
#: Transcription or Emotion highlights that entry rather than Analysis.
_ANALYSIS_NAV_KEYS = {"transcribe": "stt", "emotion": "emotion"}

#: The result region each workflow page swaps its job card into. Named per page
#: because both forms target their own region, and a shared id would make the
#: enroll submit re-render the analyze page's region.
_ANALYSIS_JOB_REGION = "analysis-job-region"
_ENROLL_JOB_REGION = "enroll-job-region"


def _verifiable_speakers(request: Request) -> list[dict[str, str]]:
    """Active speakers that verification can actually be run against.

    ``SpeakerEngine.verify`` loads the profile for the active embedding model, so
    a speaker without one would fail at run time with a backend error rather than
    a form error. Offering only speakers that have one turns a possible failure
    into an impossible submission.
    """
    try:
        with request.app.state.service_state.lease() as runtime:
            stats = runtime.repository.list_speaker_model_stats()
            model_key = runtime.embedder.model_key
            rows = runtime.repository.list_speakers()
    except Exception:
        return []
    return [
        {
            "speakerId": str(row["external_id"]),
            "displayName": str(row["display_name"] or row["external_id"]),
        }
        for row in rows
        if any(item["model_key"] == model_key for item in stats.get(str(row["external_id"]), []))
    ]


def _analysis_operation(request: Request) -> str:
    """The operation the analysis form should preselect, from ``?operation=``.

    An unrecognised or absent value yields the empty string, which leaves the
    select on its first option. Rejecting the request instead would make a
    mistyped link an error page over a cosmetic preference.
    """
    operation = request.query_params.get("operation", "").strip()
    return operation if operation in {name for name, _, _ in _ANALYSIS_OPERATIONS} else ""


@pass_context
def _duration(context: Any, value: Any) -> str:
    """Render a duration with locale-aware unit suffixes.

    The unit abbreviations are presentation text, so they follow the page locale
    through the same catalogue as the rest of the chrome. `t` is injected by both
    ``_context`` and ``_locale_context``; the Turkish literals here are only a
    fallback for a template rendered without either.
    """
    t = context.get("t")

    def unit(key: str, fallback: str) -> str:
        translated = t(key) if callable(t) else ""
        return translated or fallback

    second = unit("unit.second", "sn")
    minute = unit("unit.minute", "dk")
    hour = unit("unit.hour", "sa")
    try:
        seconds = max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return "—"
    if seconds < 60:
        return f"{seconds:.0f} {second}"
    minutes, remainder = divmod(int(seconds), 60)
    if minutes < 60:
        return f"{minutes} {minute} {remainder} {second}"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} {hour} {minutes} {minute}"


def _bytes(value: Any) -> str:
    try:
        size = max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return "—"
    units = ("B", "KB", "MB", "GB", "TB")
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return "—"


def _timestamp(value: Any) -> str:
    """Render a media position as mm:ss for transcript jump targets."""
    try:
        seconds = max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return "0:00"
    minutes, remainder = divmod(int(seconds), 60)
    if minutes < 60:
        return f"{minutes}:{remainder:02d}"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{remainder:02d}"


def _utterances(segments: Any, gap: float = 0.6) -> list[dict[str, Any]]:
    """Group word/phrase segments into readable utterances.

    `TranscriptSegment` carries only start, end, text and confidence — no channel
    or speaker — so a two-column caller/agent chat layout is not derivable from
    this payload. Adjacent segments separated by less than `gap` seconds are
    merged; a longer silence starts a new utterance.
    """
    if not isinstance(segments, list):
        return []
    merged: list[dict[str, Any]] = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        text = str(segment.get("text") or "").strip()
        if not text:
            continue
        try:
            start = float(segment.get("startSeconds") or 0.0)
            end = float(segment.get("endSeconds") or 0.0)
        except (TypeError, ValueError):
            continue
        if merged and start - merged[-1]["end"] <= gap:
            merged[-1]["text"] = f"{merged[-1]['text']} {text}".strip()
            merged[-1]["end"] = max(merged[-1]["end"], end)
        else:
            merged.append({"start": start, "end": end, "text": text})
    return merged


def _emotion_windows(emotion: Any) -> list[dict[str, Any]]:
    """Flatten emotion tracks into one time-ordered list of labelled windows.

    Handles both shapes the API produces: a standalone `emotion` result and the
    copy embedded in a `process` payload. Windows without a summary (no speech
    found in that window) are dropped because they carry no sentiment to show.
    """
    if not isinstance(emotion, dict):
        return []
    rows: list[dict[str, Any]] = []
    tracks = emotion.get("tracks")
    if not isinstance(tracks, list):
        return []
    for track in tracks:
        if not isinstance(track, dict):
            continue
        label = str(track.get("speakerLabel") or "—")
        windows = track.get("windows")
        if not isinstance(windows, list):
            continue
        for window in windows:
            if not isinstance(window, dict):
                continue
            summary = window.get("summary")
            if not isinstance(summary, dict):
                continue
            try:
                start = float(window.get("startSeconds") or 0.0)
                end = float(window.get("endSeconds") or 0.0)
            except (TypeError, ValueError):
                continue
            if end <= start:
                continue
            sentiment_scores = summary.get("sentimentScores")
            rows.append(
                {
                    "start": start,
                    "end": end,
                    "speaker": label,
                    "emotion": str(summary.get("dominantEmotion") or "—"),
                    "sentiment": str(summary.get("dominantSentiment") or "—"),
                    "emotion_score": summary.get("dominantEmotionScore"),
                    "sentiment_scores": sentiment_scores
                    if isinstance(sentiment_scores, dict)
                    else {},
                }
            )
    return sorted(rows, key=lambda item: item["start"])


def _emotion_overall(emotion: Any) -> dict[str, Any] | None:
    """Pick the dominant emotion/sentiment for the whole recording, if any."""
    if not isinstance(emotion, dict):
        return None
    tracks = emotion.get("tracks")
    if not isinstance(tracks, list):
        return None
    for track in tracks:
        if isinstance(track, dict) and isinstance(track.get("summary"), dict):
            summary = track["summary"]
            return {
                "emotion": str(summary.get("dominantEmotion") or "—"),
                "sentiment": str(summary.get("dominantSentiment") or "—"),
                "emotion_score": summary.get("dominantEmotionScore"),
            }
    return None


def _speaker_results(result: Any) -> list[dict[str, Any]]:
    """Per-speaker identification rows, whatever shape the operation returned.

    The UI analyze flow produces different envelopes per operation:
    `identify` (multi-metric) returns `{results: [SpeakerResult, ...]}`,
    `process` returns `{speakers: [SpeakerResult, ...]}`, a plain candidate
    result exposes `{candidates: [...]}`, and `verify` returns a flat
    `{speakerId, decision, similarity, threshold}`. The result card reads all
    four so the identity gauge and the match table are not limited to `process`.
    """
    if not isinstance(result, dict):
        return []
    for key in ("results", "speakers"):
        rows = result.get(key)
        if isinstance(rows, list):
            return [row for row in rows if isinstance(row, dict)]
    candidates = result.get("candidates")
    if isinstance(candidates, list):
        return [{"candidates": [c for c in candidates if isinstance(c, dict)]}]
    # `verify` returns its own flat envelope (speakerId/decision/similarity/
    # threshold) with no list wrapper, so it needs folding into the same
    # one-row shape the gauge and match table read. Without this the decision
    # is left stranded in the raw JSON details.
    if (
        isinstance(result.get("speakerId"), str)
        and "decision" in result
        and result.get("similarity") is not None
    ):
        return [
            {
                "identity": result.get("speakerId"),
                "similarity": result.get("similarity"),
                "decision": result.get("decision"),
                "metric": result.get("metric"),
            }
        ]
    return []


def _result_summary(result: Any) -> list[dict[str, Any]]:
    """A one-glance outcome line for a finished job, whatever shape it returned.

    Two families reach the job card and they answer different questions:

    * An **enrollment** run over a managed source serialises `BatchEnrollmentResult`
      (`totalFiles`/`newCount`/`existingCount`/`failedCount`). It reports how many
      candidate *audio files* it processed and whether each speaker was created or
      extended, which is the outcome an operator enrolling a catalog actually wants.
    * A **process/identify** run serialises `ProcessingResult` (`speakers[]`). A
      "candidate record" there is a detected speaker, so the line counts speakers
      and splits them into matched (an identity was returned) and unknown.

    Anything else (verify, emotion, transcript) has no meaningful aggregate here,
    so an empty list hides the block rather than printing a misleading zero.
    """
    if not isinstance(result, dict):
        return []
    if "totalFiles" in result or "newCount" in result:
        return [
            {"label": "result.summary.files", "value": int(result.get("totalFiles") or 0)},
            {"label": "result.summary.new_speakers", "value": int(result.get("newCount") or 0)},
            {
                "label": "result.summary.updated_speakers",
                "value": int(result.get("existingCount") or 0),
            },
            {"label": "result.summary.skipped", "value": int(result.get("failedCount") or 0)},
        ]
    rows = result.get("speakers")
    if isinstance(rows, list) and rows:
        speakers = [row for row in rows if isinstance(row, dict)]
        matched = sum(1 for row in speakers if row.get("identity"))
        return [
            {"label": "result.summary.speakers", "value": len(speakers)},
            {"label": "result.summary.matched", "value": matched},
            {"label": "result.summary.unknown", "value": len(speakers) - matched},
        ]
    return []


def _similarity_pct(value: Any) -> float:
    """Map a similarity score onto a 0–100 gauge sweep.

    Scores are similarities and may be negative (cosine runs -1..1), so the value
    is clamped into the range rather than trusted. The raw score is always shown
    as text next to the gauge, so this only drives the arc length.
    """
    try:
        score = float(value)
    except (TypeError, ValueError):
        return 0.0
    if score != score:  # NaN
        return 0.0
    return max(0.0, min(100.0, (score + 1.0) / 2.0 * 100.0))


@pass_context
def _record_duration(context: Any, value: Any) -> str:
    """Render a record's length, or an em dash when it could not be read.

    ``_duration`` maps ``None`` to zero, which is right for a stored total that is
    genuinely absent but wrong for a file whose header would not parse: an
    unreadable recording must not read as "0 s".
    """
    if value is None:
        return "—"
    return _duration(context, value)


@pass_context
def _speaker_label_display(context: Any, label: Any) -> str:
    """Format an internal speaker handle like SPEAKER_00 to Konuşmacı 1 (SPEAKER_00)."""
    if not label:
        return "—"
    text = str(label).strip()
    match = re.match(r"^SPEAKER_?(\d+)$", text, re.IGNORECASE)
    if match:
        spk_idx = int(match.group(1)) + 1
        t = context.get("t")
        prefix = t("result.col.speaker") if callable(t) else "Konuşmacı"
        return f"{prefix or 'Konuşmacı'} {spk_idx} ({text})"
    return text


templates.env.filters["duration"] = _duration
templates.env.filters["record_duration"] = _record_duration
templates.env.filters["bytes"] = _bytes
templates.env.filters["timestamp"] = _timestamp
templates.env.filters["utterances"] = _utterances
templates.env.filters["emotion_windows"] = _emotion_windows
templates.env.filters["emotion_overall"] = _emotion_overall
templates.env.filters["similarity_pct"] = _similarity_pct
templates.env.filters["speaker_results"] = _speaker_results
templates.env.filters["speaker_label_display"] = _speaker_label_display
templates.env.filters["result_summary"] = _result_summary


def _selected_source(request: Request, sources: list[dict[str, Any]]) -> dict[str, Any] | None:
    source_id = request.query_params.get("source", "").strip()
    return next((source for source in sources if source.get("id") == source_id), None)


def _find_source(
    request: Request,
    source_id: str | None,
    *,
    require_managed: bool = False,
    require_enabled: bool = False,
) -> dict[str, Any] | None:
    """Look up a data source by id, optionally restricted to usable ones.

    Workflow mutations only run on sources the inventory can walk
    (``require_managed``) and the operator has not disabled
    (``require_enabled``); for them a source failing either check is
    indistinguishable from a missing one.
    """
    sources = available_data_sources(
        request.app.state.data_sources, request.app.state.service_state.config
    )
    source = next((item for item in sources if str(item.get("id")) == str(source_id or "")), None)
    if source is None:
        return None
    if require_managed and not source.get("managed", True):
        return None
    if require_enabled and not source.get("enabled", True):
        return None
    return source


def _page_source(
    request: Request, sources: list[dict[str, Any]], source_id: str | None = None
) -> dict[str, Any] | None:
    """The source a workflow page shows: its stored choice or the query param.

    Disabled sources read as absent; unmanaged ones pass through so the page
    can explain why the workflow cannot run on them.
    """
    source = next((item for item in sources if str(item.get("id")) == str(source_id or "")), None)
    if source is None:
        source = _selected_source(request, sources)
    if source is not None and not source.get("enabled", True):
        source = None
    return source


def _request_locale(request: Request) -> str:
    """The request's negotiated UI locale, from the cookie or Accept-Language."""
    return resolve_locale(
        request.cookies.get(LOCALE_COOKIE), request.headers.get("accept-language", "")
    )


def _context(request: Request, active_page: str) -> dict[str, Any]:
    state = request.app.state.service_state
    config = state.config
    sources = available_data_sources(request.app.state.data_sources, config)
    try:
        active_jobs = request.app.state.job_manager.snapshots()
        active_job = request.app.state.job_manager.snapshot()
    except RuntimeError:
        active_jobs = []
        active_job = None
    locale = _request_locale(request)
    return {
        "request": request,
        "active_page": active_page,
        "nav_items": _NAV_ITEMS,
        "app_version": __version__,
        "config": config,
        "sources": sources,
        "selected_source": _selected_source(request, sources),
        "active_job": active_job,
        "active_jobs": active_jobs,
        "source_warning": request.app.state.data_sources.warning,
        "locale": locale,
        "t": translator(locale),
        # Return address for the language switch: path plus any query, with no
        # dangling "?".  Templates percent-encode it where used as ``next``.
        "locale_switch_here": request.url.path
        + (("?" + request.url.query) if request.url.query else ""),
        "locale_codes": list(LOCALES),
        "locale_labels": dict(LOCALE_LABELS),
        "ui_strings": js_strings(locale),
    }


_JOB_KIND_LABEL_KEYS = {
    "analyze": "jobkind.analyze",
    "enroll": "jobkind.enroll",
    "benchmark": "jobkind.benchmark",
}
_ADMIN_NOTICES = {
    "advanced_validated": "notice.advanced_validated",
    "advanced_applied": "notice.advanced_applied",
    "advanced_saved": "notice.advanced_saved",
    "benchmarks_deleted": "notice.benchmark_deleted",
    "benchmarks_restored": "notice.benchmark_restored",
    "benchmark_queued": "notice.benchmark_queued",
}

#: Notices the enroll page reports after a PRG redirect.
_ENROLL_NOTICES = {
    "queued": "notice.enroll_queued",
    "filters_saved": "notice.filters_saved",
    "filters_reset": "notice.filters_reset",
    "imported": "notice.import_imported",
}

#: What the advanced settings form can be asked to do, mapped to the notice its
#: redirect reports. Keeping both in one place means the router cannot apply a
#: configuration for an unknown button.
_ADVANCED_ACTIONS = {
    "validate": "advanced_validated",
    "apply": "advanced_applied",
    "save": "advanced_saved",
}


def _msg(request: Request, key: str, **params: Any) -> str:
    """Look up operator-facing text in the presentation catalogue.

    The router builds notices and errors, so they need the same locale as the
    templates. Using the catalogue keeps Turkish as the source language instead
    of scattering literals through the route handlers.
    """
    return translate(
        key,
        _request_locale(request),
        **params,
    )


def _admin_notice(request: Request) -> str:
    """Localized notice of an admin screen, read from the redirect's query.

    The settings notices carry the number of keys an apply changed; it travels
    as the redirect's ``changed`` query parameter because a redirect cannot
    carry a rendered message.
    """
    notice = request.query_params.get("notice", "")
    if notice not in _ADMIN_NOTICES:
        return ""
    raw = request.query_params.get("changed", "0")
    changed = int(raw) if raw.isdigit() else 0
    return _msg(request, _ADMIN_NOTICES[notice], changed=changed)


def _enroll_notice(request: Request) -> str:
    """Localized notice of the enroll screen, read from the redirect's query."""
    key = _ENROLL_NOTICES.get(request.query_params.get("notice", ""), "")
    return _msg(request, key) if key else ""


def _config_error(exc: Exception) -> str:
    """Flatten a configuration failure into one line naming the offending keys.

    The advanced form edits the whole schema, so "invalid input" without a key is
    unusable. Pydantic reports one location per error and those locations are the
    dotted configuration paths the form already labels its fields with; a
    whole-model rule (``min_top1_top2_margin`` and friends) has no location and is
    reported as its own sentence.
    """
    if not isinstance(exc, ValidationError):
        return str(exc)
    parts: list[str] = []
    for error in exc.errors():
        location = ".".join(str(item) for item in error["loc"])
        parts.append(f"{location}: {error['msg']}" if location else str(error["msg"]))
    return "; ".join(parts) or str(exc)


def _unusable_source_notice(
    request: Request,
    sources: list[dict[str, Any]],
    source_id: str | None,
    resolved: dict[str, Any] | None,
) -> str:
    """Explain a requested source that resolves to nothing usable.

    A stale link to a source that is disabled or has been removed would
    otherwise drop the operator on the empty state with no reason, which reads
    as a broken form rather than a source problem.
    """
    requested = str(source_id or request.query_params.get("source", "") or "").strip()
    if not requested or resolved is not None:
        return ""
    match = next((item for item in sources if str(item.get("id")) == requested), None)
    return _msg(
        request,
        "src.disabled_notice",
        name=str(match.get("name", requested)) if match is not None else requested,
    )


def _busy_message(request: Request) -> str:
    """Operator-facing text for the catalog-writer slot being occupied.

    Only one catalog writer (a benchmark or a bulk registration) may run at a
    time, so a second one is refused rather than queued and the message has to
    say plainly what holds the slot and where to watch it. UI copy is Turkish
    while the machine-facing `JobBusyError` text stays English.
    """
    try:
        active = request.app.state.job_manager.snapshot()
    except RuntimeError:
        active = None
    if not isinstance(active, dict) or not active.get("active", True):
        return _msg(request, "error.job_busy_generic")
    kind = _msg(request, _JOB_KIND_LABEL_KEYS.get(str(active.get("kind") or ""), "jobkind.other"))
    # The snapshot names the file under `currentFile`; `current` is not a field.
    current = str(active.get("currentFile") or "").strip()
    detail = f" · {current}" if current else ""
    return _msg(request, "error.job_busy_detail", kind=kind, detail=detail)


def _limit_message(request: Request) -> str:
    """Operator-facing text for the one-shot concurrency cap being reached."""
    return _msg(request, "error.job_limit_detail")


def _recent_result(request: Request) -> dict[str, Any] | None:
    """Newest completed job that carries a result, for the workspace summary.

    The workspace should let an operator resume without opening Jobs, so it reads
    the durable store rather than the live manager — the summary then survives a
    restart. Only the fields the card needs are returned; the payload itself
    stays on the Jobs page.
    """
    try:
        jobs = request.app.state.job_store.list(10)
    except Exception:
        return None
    for job in jobs:
        if not isinstance(job, dict) or job.get("state") != "completed":
            continue
        if job.get("result") is None:
            continue
        return {
            "jobId": str(job.get("jobId") or ""),
            "kind_key": _JOB_KIND_LABEL_KEYS.get(str(job.get("kind") or ""), "jobkind.other"),
            "name": str(job.get("currentFile") or "").strip(),
        }
    return None


def _workspace_readiness(request: Request, sources: list[dict[str, Any]]) -> dict[str, Any]:
    """Source readiness and catalog coverage for the workspace header.

    Readiness is derived from the already-resolved source list; coverage needs the
    repository, so it is queried inside the runtime lease and degrades to
    ``catalog_available: False`` when the runtime or database is unreachable,
    rather than taking the whole page down.
    """
    readiness: dict[str, Any] = {
        "sources_ready": sum(1 for source in sources if source.get("enabled", True)),
        "sources_total": len(sources),
        "catalog_available": False,
        "catalog_covered": 0,
        "catalog_total": 0,
    }
    try:
        with request.app.state.service_state.lease() as runtime:
            rows = runtime.repository.list_speakers(include_inactive=False)
    except Exception:
        return readiness
    readiness["catalog_available"] = True
    readiness["catalog_total"] = len(rows)
    readiness["catalog_covered"] = sum(1 for row in rows if int(row["profile_count"] or 0) > 0)
    return readiness


def _locale_context(request: Request) -> dict[str, Any]:
    """Locale helpers for partials that render outside the page shell.

    `job_detail.html` is swapped on its own by HTMX, so it does not pass through
    `_context()`. It still needs the translator, or a translated partial would
    raise `t is undefined` on every job poll.
    """
    locale = _request_locale(request)
    return {"locale": locale, "t": translator(locale), "ui_strings": js_strings(locale)}


def _partial(
    request: Request,
    name: str,
    context: dict[str, Any],
    *,
    status_code: int = 200,
):
    """Render an HTMX-swapped partial with the locale helpers merged in.

    Partials do not pass through `_context()`, so without this they would raise
    `t is undefined` as soon as a template used the translator.
    """
    return templates.TemplateResponse(
        request=request,
        name=name,
        context={**context, **_locale_context(request)},
        status_code=status_code,
    )


def _render(
    request: Request,
    name: str,
    *,
    context: dict[str, Any] | None = None,
    status_code: int = 200,
):
    # The template stem is the page key, so a page that does not pass ``active_page``
    # itself still marks the right panel entry. Splitting on "/" only would leave
    # "sources.html" as the key, which matches no destination.
    values = _context(request, name.rsplit("/", 1)[-1].removesuffix(".html"))
    if context:
        values.update(context)
    return templates.TemplateResponse(
        request=request,
        name=name,
        context=values,
        status_code=status_code,
    )


def _sources_page(request: Request, *, error: str | None = None, status_code: int = 200):
    notice = {
        "added": "notice.source_added",
        "updated": "notice.source_updated",
        "deleted": "notice.source_deleted",
        "imported": "notice.import_imported",
    }.get(request.query_params.get("notice", ""), "")
    notice = _msg(request, notice) if notice else ""
    state = request.app.state.service_state
    return _render(
        request,
        "sources.html",
        context={
            "notice": notice,
            "error": error,
            # The import panel is shared with the analyse screen, so this page must
            # carry the same controls and limits the partial reads.
            "import_enabled": state.config.api.import_enabled,
            "import_url_enabled": (
                state.config.api.import_enabled and state.config.api.import_url_enabled
            ),
            "import_max_mb": round(state.config.api.max_upload_bytes / (1024 * 1024), 1),
        },
        status_code=status_code,
    )


def _source_inventory(
    request: Request, source: dict[str, Any], *, probe: DurationProbe | None = None
) -> list[dict[str, Any]]:
    """Load the same lightweight inventory used by the JSON source view."""

    state = request.app.state.service_state
    if source.get("id") == "active-database":
        return database_inventory(state.config.paths.database.expanduser())
    if not source.get("managed", True):
        return []
    ensure_allowed_data_path(source["path"], state.config.api.allowed_data_roots)
    return request.app.state.data_sources.inventory(str(source["id"]), probe=probe)


def _truthy(raw: str) -> bool:
    """Checkbox-style values arrive as absent-or-present form or query fields."""
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _query_flag(request: Request, name: str) -> bool:
    return _truthy(request.query_params.get(name, ""))


#: Rows in the catalog table. Every row carries a checkbox, two links and an inline
#: edit form, so the page cost grows with the catalog; 50 keeps a page of them
#: scannable and the DOM small enough that the integrity card stays responsive.
CATALOG_SPEAKERS_PER_PAGE = 50

#: Ids beginning with a digit have no letter to file under, so they share one bucket
#: rather than being unreachable from the index.
_CATALOG_DIGIT_BUCKET = "0-9"


def _letter_index(speaker_id: str) -> str:
    """The A-Z bucket a speaker id files under, or ``""`` when it has no letter.

    Turkish names romanise to ASCII ids ("AhmetBSD-…"), so the first character is
    what an operator scans for; anything that does not start with a letter or a digit
    files under no bucket and stays reachable through the search box.
    """
    first = str(speaker_id)[:1].casefold()
    if first.isdigit():
        return _CATALOG_DIGIT_BUCKET
    if first.isalpha() and first.isascii():
        return first.upper()
    return ""


def _catalog_letter_buckets(speakers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The index bar: one entry per letter that actually has speakers.

    A letter with no speakers is rendered as an inert span rather than a link that
    would produce an empty page, so the bar shows the shape of the catalog instead
    of 26 dead links.
    """
    counts: dict[str, int] = {}
    for item in speakers:
        bucket = _letter_index(item["speakerId"])
        if bucket:
            counts[bucket] = counts.get(bucket, 0) + 1
    ordered = [_CATALOG_DIGIT_BUCKET] if _CATALOG_DIGIT_BUCKET in counts else []
    ordered += [letter for letter in sorted(counts) if letter != _CATALOG_DIGIT_BUCKET]
    return [{"key": letter, "count": counts[letter]} for letter in ordered]


def _catalog_pagination(
    request: Request, *, total_count: int, speakers_only: bool
) -> dict[str, Any]:
    """Pager state for the catalog table, scoped to the active filter.

    The scope carries ``q``/``letter``/``includeInactive`` so paging never silently
    widens the list the operator narrowed, and the links are plain URLs so paging
    works without JavaScript; the live search supplies ``speakersOnly`` on top so the
    table-only swap keeps its behaviour on every page.
    """
    scope: dict[str, Any] = {}
    query = request.query_params.get("q", "").strip()
    if query:
        scope["q"] = query
    letter = request.query_params.get("letter", "").strip()
    if letter:
        scope["letter"] = letter
    if _query_flag(request, "includeInactive"):
        scope["includeInactive"] = "1"
    if speakers_only:
        scope["speakersOnly"] = "1"
    try:
        page = int(request.query_params.get("page", "1"))
    except ValueError:
        page = 1
    return _pagination(
        path="/ui/catalog",
        page=page,
        total_count=total_count,
        per_page=CATALOG_SPEAKERS_PER_PAGE,
        scope=scope,
    )


def _catalog_page(
    request: Request,
    *,
    error: str | None = None,
    status_code: int = 200,
    speakers_only: bool = False,
) -> Any:
    """Render the catalog, or only its speaker table when ``speakers_only``.

    The live search swaps just the table, so a keystroke must not re-run the
    duplicate cross-check: that queries every speaker against the whole catalog
    and is the reason the region is rendered on its own instead of the page.
    """
    state = request.app.state.service_state
    query = request.query_params.get("q", "").strip()
    # One A-Z bucket, or none: an unknown key would silently filter to an empty
    # catalog, so it is dropped rather than honoured.
    letter = request.query_params.get("letter", "").strip().upper()
    if letter != _CATALOG_DIGIT_BUCKET and not (
        len(letter) == 1 and letter.isascii() and letter.isalpha()
    ):
        # Anything else would filter the catalog down to nothing.
        letter = ""
    include_inactive = _query_flag(request, "includeInactive")
    selected_id = request.query_params.get("speaker", "").strip()
    # The duplicate cross-check queries every speaker against the whole catalog, so
    # it stays off the default render and runs when the operator asks for it.
    duplicates_checked = _query_flag(request, "duplicates")
    all_speakers: list[dict[str, Any]] = []
    speakers: list[dict[str, Any]] = []
    selected_speaker: dict[str, Any] | None = None
    references: list[dict[str, Any]] = []
    coherence: dict[str, Any] | None = None
    duplicates: dict[str, Any] | None = None
    matches: list[dict[str, Any]] = []
    min_score = 0.0
    match_total = 0
    page_error = error
    try:
        with state.lease() as runtime:
            stats = runtime.repository.list_speaker_model_stats()
            # Stored in the database, so this column costs no file access.
            speech_seconds = runtime.repository.speech_duration_by_speaker()
            for row in runtime.repository.list_speakers(include_inactive=include_inactive):
                external_id = str(row["external_id"])
                models = [
                    {
                        "modelKey": str(item["model_key"]),
                        "referenceCount": int(item["reference_count"]),
                    }
                    for item in stats.get(external_id, [])
                ]
                all_speakers.append(
                    {
                        "speakerId": external_id,
                        "displayName": row["display_name"] or external_id,
                        "speakerType": row["speaker_type"] or "UNSPECIFIED",
                        "active": bool(row["active"]),
                        "speechDurationSeconds": speech_seconds.get(external_id, 0.0),
                        "configMismatch": False,
                        "models": models,
                    }
                )
            coherence = build_coherence_report(
                runtime.repository,
                runtime.search,
                runtime.config,
                model_key=runtime.embedder.model_key,
                checks={"config", "thinSpeakers", "coverage"},
            )
            mismatched = set(coherence["checks"].get("config", {}).get("speakerIds", []))
            for item in all_speakers:
                item["configMismatch"] = item["speakerId"] in mismatched
            if duplicates_checked and not speakers_only:
                duplicates = build_coherence_report(
                    runtime.repository,
                    runtime.search,
                    runtime.config,
                    model_key=runtime.embedder.model_key,
                    checks={"duplicates"},
                )["checks"]["duplicates"]
                ref_counts = _reference_counts(runtime)
                names = {item["speakerId"]: item["displayName"] for item in all_speakers}

                def add_match(pair: dict[str, Any], kind: str) -> None:
                    source_id = str(pair["sourceId"])
                    target_id = str(pair["targetId"])
                    matches.append(
                        {
                            "key": f"{source_id}|{target_id}",
                            "sourceId": source_id,
                            "targetId": target_id,
                            "sourceName": names.get(source_id, source_id),
                            "targetName": names.get(target_id, target_id),
                            "sourceRefs": ref_counts.get(source_id, 0),
                            "targetRefs": ref_counts.get(target_id, 0),
                            "score": float(pair["score"]),
                            "kind": kind,
                        }
                    )

                for cluster in duplicates["autoMergeCandidates"]:
                    for pair in cluster["scores"]:
                        add_match(pair, "cluster")
                for pair in duplicates["suggestions"]:
                    add_match(pair, "suggestion")
                matches.sort(key=lambda item: (-item["score"], item["sourceId"]))
                duplicates["matches"] = matches
                # Judging a match by ear plays the speakers' references from
                # their original library files, so only references that still
                # name a registered, present file offer a control.
                involved = {
                    speaker_id
                    for match in matches
                    for speaker_id in (match["sourceId"], match["targetId"])
                }
                duplicates["playback"] = _speaker_playback_links(request, state.config, involved)
                # The filter's "auto" value is the threshold at which the detector
                # itself considers a merge safe, so the default view is the matches it
                # would have auto-merged and the weaker suggestions stay out until the
                # operator lowers the bar to review them.
                default_score = state.config.speaker_management.duplicate_score_threshold
                requested = request.query_params.get("minScore", "").strip()
                try:
                    min_score = float(requested) if requested else default_score
                except ValueError:
                    min_score = default_score
                min_score = min(1.0, max(0.0, min_score))
                match_total = len(matches)
                # The filter really removes rows, which is what lets select-all and
                # deselect-all mean "within what I am looking at".
                matches = [match for match in matches if match["score"] >= min_score]
                for match in matches:
                    match["selected"] = True
            if selected_id:
                selected_speaker = next(
                    (item for item in all_speakers if item["speakerId"] == selected_id),
                    None,
                )
                if selected_speaker is not None:
                    references = [
                        serialize_reference(reference)
                        for reference in runtime.repository.list_references(
                            runtime.embedder.model_key,
                            selected_id,
                            active_only=False,
                        )
                    ]
            needle = query.casefold()
            if needle:
                speakers = [
                    item
                    for item in all_speakers
                    if needle in str(item["speakerId"]).casefold()
                    or needle in str(item["displayName"]).casefold()
                    or needle in str(item["speakerType"]).casefold()
                ]
            else:
                speakers = list(all_speakers)
            if letter:
                # Only filter when a bucket is actually chosen: an unset letter
                # means "the whole index", not "the bucket named ''".
                speakers = [item for item in speakers if _letter_index(item["speakerId"]) == letter]
            # Sorted by id so the list is predictable and the A-Z bar means
            # something: an index over an arbitrary order is not an index.
            speakers.sort(key=lambda item: str(item["speakerId"]).casefold())
    except Exception as exc:
        page_error = page_error or str(exc)
    # The catalog can hold thousands of speakers, and every row carries a checkbox,
    # three links and an inline edit form. Rendering all of them made the page slow
    # and unusable, so the table shows one page and the pager below it walks the rest.
    speaker_total = len(speakers)
    catalog_pager = _catalog_pagination(
        request, total_count=speaker_total, speakers_only=speakers_only
    )
    offset = (catalog_pager["page"] - 1) * catalog_pager["perPage"]
    speakers = speakers[offset : offset + catalog_pager["perPage"]]
    letter_buckets = _catalog_letter_buckets(all_speakers)
    if speakers_only:
        # The live search re-renders the table alone; the integrity card, the
        # duplicate cross-check and the selected speaker's references are not part
        # of it, and repeating them per keystroke is what would freeze the screen.
        return _partial(
            request,
            "partials/catalog_speakers.html",
            {
                "speakers": speakers,
                "catalog_query": query,
                "catalog_letter": letter,
                "catalog_letter_buckets": letter_buckets,
                "include_inactive": include_inactive,
                "speaker_count": len(all_speakers),
                "catalog_total": speaker_total,
                "catalog_pager": catalog_pager,
                "speakers_only": True,
            },
            status_code=status_code,
        )
    notices = {
        "updated": "notice.speaker_updated",
        "deleted": "notice.speaker_deleted",
        "restored": "notice.speaker_restored",
        "merged": "notice.speakers_merged",
        "purged": "notice.speaker_purged",
    }
    return _render(
        request,
        "catalog.html",
        context={
            "active_page": "catalog",
            "catalog_query": query,
            "catalog_letter": letter,
            "catalog_letter_buckets": letter_buckets,
            "include_inactive": include_inactive,
            "speakers": speakers,
            "speaker_count": len(all_speakers),
            "catalog_total": speaker_total,
            "catalog_pager": catalog_pager,
            "selected_speaker": selected_speaker,
            "references": references,
            "coherence": coherence,
            "duplicates_checked": duplicates_checked,
            "duplicates": duplicates,
            "matches": matches,
            "min_score": min_score,
            "match_total": match_total,
            "notice": _msg(request, notices[request.query_params["notice"]])
            if request.query_params.get("notice", "") in notices
            else "",
            "error": page_error,
        },
        status_code=status_code,
    )


def _system_snapshot(request: Request) -> tuple[dict[str, Any], str | None]:
    state = request.app.state.service_state
    try:
        with state.lease() as runtime:
            runtime.repository.db.connection.execute("SELECT 1").fetchone()
            return (
                {
                    "database": "ready",
                    "embedding": runtime.embedder.model_key,
                    "search": f"{runtime.search.config.backend}:{runtime.search.config.metric}",
                    "emotion": (
                        runtime.emotion.model_key if runtime.emotion is not None else "disabled"
                    ),
                    "transcription": (
                        runtime.transcription.engine.model_id
                        if runtime.transcription is not None
                        and hasattr(runtime.transcription.engine, "model_id")
                        else "disabled"
                    ),
                    "dataSources": request.app.state.data_sources.warning or "ready",
                },
                None,
            )
    except Exception as exc:
        return {}, str(exc)


def _config_diff_count(candidate: ApplicationConfig, active: ApplicationConfig) -> int:
    """How many configuration values `candidate` would change relative to `active`.

    The validate action reports this so an administrator learns the size of an edit
    before committing to the rebuild that applying it triggers. Comparing the two dumps
    counts a key set to its own default as unchanged, which is what "nothing changes
    here" means to an administrator who opened a value, read it and closed it again.
    """
    before = active.model_dump(mode="json")
    after = candidate.model_dump(mode="json")

    def differences(left: Any, right: Any) -> int:
        if isinstance(left, Mapping) and isinstance(right, Mapping):
            return sum(differences(left.get(key), right.get(key)) for key in set(left) | set(right))
        return 0 if left == right else 1

    return differences(before, after)


def _benchmark_run_row(run: dict[str, Any]) -> dict[str, Any]:
    """A history-table row: run identity plus its headline scores.

    A ``single`` record carries its scores at the top of the report; a
    ``model-comparison`` or ``scaling`` record holds one report per model or
    per scale, so the best sub-run stands in for the headline and the detail
    page shows every sub-report.
    """
    report = run.get("report") or {}
    rows = report.get("models") or report.get("scales") or []
    source = report
    if rows:
        source = max(rows, key=lambda row: float(row.get("top1Accuracy") or 0.0))
    return {
        "id": run.get("id"),
        "kind": run.get("kind"),
        "startedAt": run.get("startedAt"),
        "durationSeconds": run.get("durationSeconds"),
        "model": source.get("model"),
        "files": source.get("files"),
        "top1Accuracy": source.get("top1Accuracy"),
        "unknownRejectionRate": source.get("unknownRejectionRate"),
    }


def _benchmark_settings_rows(
    request: Request, configuration: dict[str, Any]
) -> list[dict[str, Any]]:
    """The configuration values that decide a run's outcome, as label/value rows.

    The stored scope holds the whole configuration dump; the detail page shows
    the handful of keys an operator compares between runs up front, and the
    full dump below it. Booleans are localised here so the template stays a
    renderer.
    """
    metric = str((configuration.get("search") or {}).get("metric") or "cosine")
    profile = ((configuration.get("identification") or {}).get("metric_profiles") or {}).get(
        metric
    ) or {}
    embedding = configuration.get("embedding") or {}
    search = configuration.get("search") or {}
    benchmark = configuration.get("benchmark") or {}
    on_off = {
        True: _msg(request, "common.on"),
        False: _msg(request, "common.off"),
    }

    def setting(label: str, value: Any) -> dict[str, Any]:
        if value is None:
            value = "—"
        elif isinstance(value, bool):
            value = on_off[value]
        return {"label": label, "value": value}

    return [
        setting(_msg(request, "adm.embedding_provider"), embedding.get("provider")),
        setting(_msg(request, "adm.embedding_model"), embedding.get("model")),
        setting(_msg(request, "adm.search_backend"), search.get("backend")),
        setting(_msg(request, "adm.search_metric"), metric),
        setting(
            _msg(request, "adm.bench.threshold"),
            profile.get(
                "similarity_threshold",
                (configuration.get("identification") or {}).get("similarity_threshold"),
            ),
        ),
        setting(
            _msg(request, "adm.bench.margin"),
            profile.get(
                "min_top1_top2_margin",
                (configuration.get("identification") or {}).get("min_top1_top2_margin"),
            ),
        ),
        setting(_msg(request, "adm.group.vad"), (configuration.get("vad") or {}).get("enabled")),
        setting(
            _msg(request, "adm.group.diarization"),
            (configuration.get("diarization") or {}).get("enabled"),
        ),
        setting(
            _msg(request, "adm.group.emotion"),
            (configuration.get("emotion") or {}).get("enabled"),
        ),
        setting(
            _msg(request, "bench.set.sample_rate"),
            (configuration.get("audio") or {}).get("target_sample_rate"),
        ),
        setting(_msg(request, "bench.set.warmup"), benchmark.get("warmup_runs")),
    ]


def _benchmark_detail_page(request: Request, run_id: str) -> Any:
    state = request.app.state.service_state
    record = load_benchmark_run(state.config.benchmark.history_directory, run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Benchmark run was not found")
    report = record.get("report") or {}
    scope = record.get("scope") or {}
    configuration = scope.get("configuration") or {}
    sub_rows: list[dict[str, Any]] = []
    if report.get("models"):
        sub_rows = [{"label": row.get("model"), "report": row} for row in report["models"]]
    elif report.get("scales"):
        scales = scope.get("scales") or []
        sub_rows = [
            {
                # The scale's file count is the label; it is also in the row, but
                # the stored scope list is the authoritative order.
                "label": scales[index] if index < len(scales) else row.get("files"),
                "report": row,
            }
            for index, row in enumerate(report["scales"])
        ]
    coverage = (report.get("catalog") or {}).get("coverage") or {}
    return _render(
        request,
        "benchmark_run.html",
        context={
            # The benchmarks screen is the panel entry this page opens from.
            "active_page": "benchmark",
            "run": {
                "id": record.get("id"),
                "kind": record.get("kind"),
                "startedAt": record.get("startedAt"),
                "durationSeconds": record.get("durationSeconds"),
            },
            "report": report,
            "sub_rows": sub_rows,
            "per_speaker": report.get("perSpeaker") or [],
            "confusions": report.get("topConfusions") or [],
            "failed_files": report.get("failedFiles") or [],
            "coverage": coverage,
            "scope": scope,
            "settings_rows": _benchmark_settings_rows(request, configuration),
            "configuration": configuration,
        },
    )


def _admin_page(
    request: Request,
    section: str,
    *,
    error: str | None = None,
    status_code: int = 200,
    prefill: Any = None,
) -> Any:
    state = request.app.state.service_state
    context: dict[str, Any] = {
        # Benchmarks has its own panel entry, so that screen marks itself the way
        # Transcription marks itself inside Analysis; the other admin screens keep
        # the shared Administration entry.
        "active_page": "benchmark" if section == "benchmarks" else "admin",
        "admin_section": section,
        "admin_notice": _admin_notice(request),
        "error": error,
    }
    if section == "benchmarks":
        context["benchmark_runs"] = [
            _benchmark_run_row(run)
            for run in list_benchmark_runs(state.config.benchmark.history_directory, limit=100)
        ]
        job_id = request.query_params.get("job", "").strip()
        context["benchmark_job"] = _stored_job(request, job_id) if job_id else None
        context["benchmark_datasets"] = list_benchmark_datasets(request.app.state.data_sources)[
            "datasets"
        ]
        context["trashed_runs"] = [
            _benchmark_run_row(run)
            for run in list_deleted_benchmark_runs(state.config.benchmark.history_directory)
        ]
        profile = state.config.identification.profile_for(state.config.search.metric)
        context["benchmark_defaults"] = {
            "metric": state.config.search.metric,
            "similarityThreshold": profile.similarity_threshold,
            "margin": profile.min_top1_top2_margin,
        }
        # The stored configuration of the job named by ``?edit=``, so the form
        # opens with the dataset and settings the previous run used.
        context["benchmark_prefill"] = prefill
        context["edit_job_id"] = _edit_job_id(request, prefill)
    elif section == "system":
        system, system_error = _system_snapshot(request)
        context["system_status"] = system
        context["error"] = error or system_error
    return _render(request, "admin.html", context=context, status_code=status_code)


def _record_filter_values(
    source: dict[str, Any] | None, config: ApplicationConfig
) -> RecordFilters | None:
    """Form values for the record-filter quick set of a managed folder source.

    A saved set pre-fills the form; a source without one starts from the global
    ``audio`` values so the operator sees what a run would do today. Returns
    ``None`` for sources the quick set does not apply to.
    """
    if source is None or source.get("sourceType") != "folder" or not source.get("managed", True):
        return None
    return filters_from_record(source) or RecordFilters.from_audio_config(config.audio)


def _record_filters_from_form(form: Any) -> RecordFilters | None:
    """Build the quick set from the enroll form, or ``None`` when nothing is set.

    Blank fields stay ``None`` and follow the global audio configuration. A
    non-numeric number field raises ``ValueError``; pydantic enforces the
    remaining bounds.
    """

    def optional_float(key: str) -> float | None:
        raw = str(form.get(key, "")).strip()
        if not raw:
            return None
        return float(raw)

    raw_size = str(form.get("min_size_mib", "")).strip()
    min_size_bytes: int | None = None
    if raw_size:
        min_size_bytes = int(round(float(raw_size) * 1024 * 1024))
    over_policy = str(form.get("over_policy", "")).strip() or None
    if over_policy is not None and over_policy not in {"reject", "truncate"}:
        raise ValueError(f"Unsupported over-duration policy: {over_policy}")
    crop_origin = str(form.get("crop_origin", "")).strip() or None
    if crop_origin is not None and crop_origin not in {"full", "head", "tail"}:
        raise ValueError(f"Unsupported crop origin: {crop_origin}")
    filters = RecordFilters(
        minDurationSeconds=optional_float("min_duration"),
        minSizeBytes=min_size_bytes,
        maxDurationSeconds=optional_float("max_duration"),
        overDurationPolicy=over_policy,
        cropOrigin=crop_origin,
        cropSeconds=optional_float("crop_seconds"),
    )
    return filters if filters.model_dump(exclude_none=True) else None


def _enroll_filters_region(
    request: Request,
    source_id: str,
    *,
    notice: str = "",
    error: str | None = None,
    status_code: int = 200,
):
    """Render the record-filter region for an HTMX swap.

    The quick set is re-read from the registry, so a swap right after a save or
    reset reflects what is actually persisted rather than what the form sent.
    """
    state = request.app.state.service_state
    source = _find_source(request, source_id)
    return _partial(
        request,
        "partials/enroll_filter_form.html",
        {
            "selected_source": source,
            "filter_values": _record_filter_values(source, state.config),
            "filter_notice": notice,
            "filter_error": error,
        },
        status_code=status_code,
    )


def _settings_form_context(request: Request, dumped: dict[str, Any]) -> dict[str, Any]:
    """Translate the schema projection into template-ready settings-page data."""
    form = settings_form(dumped, needle=request.query_params.get("filter", ""))
    return {
        "settings_form": form,
        "settings_pinned": form.pinned,
        "settings_groups": [
            {
                "key": group.key,
                "title": _msg(request, f"adm.group.{group.key}"),
                "count": len(group.fields),
                "fields": group.fields,
            }
            for group in form.groups
        ],
    }


def _settings_page(
    request: Request,
    *,
    error: str | None = None,
    status_code: int = 200,
    values: dict[str, Any] | None = None,
) -> Any:
    """Render the whole configuration schema as one page, in two tiers.

    `values` overrides the active configuration, so a rejected submission can be
    re-rendered with what the administrator typed instead of silently reverting
    every field they had corrected.
    """
    state = request.app.state.service_state
    dumped = state.config.model_dump(mode="json") if values is None else values
    return _render(
        request,
        "admin.html",
        context={
            "active_page": "admin",
            "admin_section": "settings",
            "admin_notice": _admin_notice(request),
            "error": error,
            **_settings_form_context(request, dumped),
        },
        status_code=status_code,
    )


def _settings_region(
    request: Request,
    *,
    notice: str = "",
    error: str | None = None,
    values: dict[str, Any] | None = None,
    status_code: int = 200,
):
    """Render the settings region for an HTMX swap.

    Same value contract as `_settings_page`: a rejection echoes the typed values back,
    a success reflects the applied configuration. The paths summary travels with the
    region because the form includes the artifact paths an apply can change.
    """
    state = request.app.state.service_state
    dumped = state.config.model_dump(mode="json") if values is None else values
    return _partial(
        request,
        "partials/admin_settings_form.html",
        {
            "config": state.config,
            **_settings_form_context(request, dumped),
            "form_notice": notice,
            "form_error": error,
        },
        status_code=status_code,
    )


def _enroll_page(
    request: Request,
    *,
    source_id: str | None = None,
    job_id: str | None = None,
    error: str | None = None,
    status_code: int = 200,
    prefill: Any = None,
) -> Any:
    state = request.app.state.service_state
    sources = available_data_sources(request.app.state.data_sources, state.config)
    source = _page_source(request, sources, source_id)
    inventory: list[dict[str, Any]] = []
    inventory_error: str | None = None
    if source is not None:
        try:
            inventory = _source_inventory(request, source, probe=DurationProbe())
        except (KeyError, OSError, ValueError, sqlite3.DatabaseError) as exc:
            inventory_error = str(exc)
    primary_job = _stored_job(request, job_id) if job_id else None
    return _render(
        request,
        "enroll.html",
        context={
            "active_page": "enroll",
            "selected_source": source,
            "inventory": inventory,
            "error": error or inventory_error,
            "unusable_notice": _unusable_source_notice(request, sources, source_id, source),
            "filter_values": _record_filter_values(source, state.config),
            # The job the operator last started, so the result renders under the
            # form they used instead of sending them to /ui/jobs: enrollment is
            # one step in a series, and the card streams to its terminal result
            # here while they read what it enrolled.
            "job": primary_job,
            "region_jobs": _region_jobs(request, "enroll", primary_job),
            "region_id": _ENROLL_JOB_REGION,
            "notice": _enroll_notice(request),
            # The stored configuration of the job named by ``?edit=``, so the
            # form opens with the scope the previous run used.
            "enroll_prefill": prefill,
            "edit_job_id": _edit_job_id(request, prefill),
            # The import panel is shared with the analyse and sources screens, so
            # this page carries the same controls and limits the partial reads.
            "import_enabled": state.config.api.import_enabled,
            "import_url_enabled": (
                state.config.api.import_enabled and state.config.api.import_url_enabled
            ),
            "import_max_mb": round(state.config.api.max_upload_bytes / (1024 * 1024), 1),
        },
        status_code=status_code,
    )


def _run_ui_enrollment(app: Any, source_id: str, payload: dict[str, Any], handle: Any) -> None:
    """Run a source enrollment after the response and persist its result."""

    handle.claim_ownership()
    state = app.state.service_state
    manager = app.state.job_manager
    try:
        with state.lease():
            result = execute_request(
                state,
                InferenceRequest(
                    operation="enroll_data_source",
                    source_id=source_id,
                    payload=payload,
                ),
                handle=handle,
            )
        if state.config.api.inference_executor != "inline":
            state.apply(state.config)
        cleaned = safe_ui_result(
            serialize(result),
            source_id=source_id,
            relative_path="",
            include_audio_url=False,
        )
        handle.set_result(cleaned)
    except Exception as exc:  # background failures are reported by JobHandle
        handle.fail(str(exc))
    finally:
        manager.finish(handle.job_id)


def _run_ui_analysis(
    app: Any,
    source_id: str,
    relative_path: str,
    payload: dict[str, Any],
    handle: Any,
) -> None:
    """Run one source-relative analysis operation after the response."""

    handle.claim_ownership()
    state = app.state.service_state
    manager = app.state.job_manager
    try:
        with state.lease() as runtime:
            result = analyze_data_source_file(
                runtime,
                app.state.data_sources,
                state.config,
                source_id,
                relative_path,
                operation=str(payload.get("operation", "identify")),
                metric=str(payload.get("metric") or "") or None,
                speaker_id=str(payload.get("speakerId") or "").strip() or None,
                handle=handle,
            )
        cleaned = safe_ui_result(
            serialize(result), source_id=source_id, relative_path=relative_path
        )
        handle.set_result(cleaned)
    except Exception as exc:
        handle.fail(str(exc))
    finally:
        manager.finish(handle.job_id)


def _queue_ui_job(
    request: Request,
    *,
    kind: str,
    total: int,
    current: str,
    phase: str,
    controllable: bool,
    job_class: str = "shared",
    config: dict[str, Any] | None = None,
) -> Any:
    """Register a durable job and return its mutable handle.

    ``config`` is the job's normalized launch configuration: persisted with the
    snapshot so a finished run can be re-run or taken back into its form.
    """

    handle = request.app.state.job_manager.begin(
        kind,
        total,
        current,
        phase=phase,
        controllable=controllable,
        job_class=job_class,
    )
    if config is not None:
        handle.set_config(config)
    return handle


# The per-kind launchers keep the queue-and-arm pair — kind, phase, job class,
# progress text and the background call — in one place per kind, so the form
# that starts a run and the re-run of a stored configuration cannot drift apart.
# Busy and limit errors propagate: each caller maps them to its own surface
# (the forms to an inline error, the re-run endpoint to a status response).


def _launch_analysis(
    request: Request, background_tasks: BackgroundTasks, config: AnalyzeJobConfig
) -> Any:
    handle = _queue_ui_job(
        request,
        kind="analyze",
        total=1,
        current="Ses dosyası hazırlanıyor…",
        phase="analyze",
        controllable=True,
        job_class="shared",
        config=config.stored(),
    )
    background_tasks.add_task(
        _run_ui_analysis,
        request.app,
        config.source_id,
        config.relative_path,
        config.payload(),
        handle,
    )
    return handle


def _launch_enroll(
    request: Request,
    background_tasks: BackgroundTasks,
    config: EnrollJobConfig,
    *,
    total: int,
) -> Any:
    handle = _queue_ui_job(
        request,
        kind="enroll",
        total=total,
        current="Envanter taranıyor…",
        phase="enroll",
        controllable=True,
        job_class="writer",
        config=config.stored(),
    )
    background_tasks.add_task(
        _run_ui_enrollment, request.app, config.source_id, config.payload(), handle
    )
    return handle


def _launch_benchmark(
    request: Request, background_tasks: BackgroundTasks, config: BenchmarkJobConfig
) -> Any:
    handle = _queue_ui_job(
        request,
        kind="benchmark",
        total=0,
        current="Yapılandırma hazırlanıyor…",
        phase="benchmark",
        controllable=True,
        job_class="writer",
        config=config.stored(),
    )
    background_tasks.add_task(
        _run_ui_benchmark, request.app, config.dataset_path, config.options, handle
    )
    return handle


#: The originating form for each job kind the UI can take back into editing.
_EDIT_ROUTES = {
    "analyze": "/ui/analyze",
    "enroll": "/ui/enroll",
    "benchmark": "/ui/admin/benchmarks",
}


def _annotate_card_actions(job: dict[str, Any] | None) -> dict[str, Any] | None:
    """Add this surface's Re-run/Edit affordances to a stored job snapshot.

    The buttons only render for a finished job whose stored configuration
    this surface can act on (see :func:`ui_card_actions`), so a card never
    offers an action that could only answer with a refusal — a JSON API
    upload launch, for example, consumed its files with its request.
    """

    if job is not None:
        rerun, editable = ui_card_actions(str(job.get("kind")), job.get("config"))
        job["cardRerun"] = rerun
        job["cardEditRoute"] = _EDIT_ROUTES.get(str(job.get("kind")), "") if editable else ""
    return job


def _stored_job(request: Request, job_id: str) -> dict[str, Any] | None:
    """The stored job with this id, falling back to the running one.

    The store holds every job a run has written, but a job that was only just
    queued lives in the manager until it persists, so the active snapshot is
    consulted before giving up. The snapshot carries the card's Re-run/Edit
    affordances (see :func:`_annotate_card_actions`), computed once per read.
    """
    job = request.app.state.job_store.get(job_id)
    if job is None:
        job = request.app.state.job_manager.get(job_id)
    return _annotate_card_actions(job)


def _region_jobs(
    request: Request, kind: str | None, primary: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """Active jobs of ``kind`` plus the primary job card for a workflow region.

    ``kind=None`` collects every active job, which is what the jobs screen
    wants: unlike a workflow region it has no single kind to filter by.
    """
    cards: list[dict[str, Any]] = []
    seen: set[str] = set()
    if primary is not None:
        cards.append(primary)
        pid = str(primary.get("jobId") or "")
        if pid:
            seen.add(pid)
    try:
        active = request.app.state.job_manager.snapshots()
    except RuntimeError:
        active = []
    for snap in active:
        if not snap.get("active", True):
            continue
        if kind is not None and snap.get("kind") != kind:
            continue
        jid = str(snap.get("jobId") or "")
        if jid and jid in seen:
            continue
        resolved = _stored_job(request, jid) if jid else _annotate_card_actions(dict(snap))
        if resolved is not None:
            cards.append(resolved)
            if jid:
                seen.add(jid)
    return cards


def _job_prefill(request: Request, kind: str) -> Any:
    """The parsed run configuration named by ``?edit=``, for form prefilling.

    The edit link is only rendered for a finished job that has a stored
    configuration, but the query parameter is still untrusted input: anything
    that does not resolve to a matching, valid configuration is ignored and
    the form renders fresh rather than half-filled.
    """
    job_id = request.query_params.get("edit", "").strip()
    if not job_id:
        return None
    job = _stored_job(request, job_id)
    if job is None or job.get("kind") != kind:
        return None
    if job.get("state") not in {"completed", "failed", "cancelled"}:
        return None
    try:
        raw = job.get("config")
        if isinstance(raw, dict) and raw.get("via") == "api":
            # A JSON API launch maps back onto a form only where its stored
            # values line up with the form's fields; anything else renders
            # fresh, like any other unresolvable edit link.
            return ui_form_config(kind, raw)
        return parse_job_config(kind, raw)
    except (ValueError, ValidationError):
        return None


def _edit_job_id(request: Request, prefill: Any) -> str:
    """The id ``?edit=`` named, when it resolved into a prefill.

    ``_job_prefill`` only returns a configuration for a finished job of the
    matching kind, so a non-empty prefill means the raw parameter is that
    job's id; without one the form renders no edit banner at all.
    """

    return request.query_params.get("edit", "").strip() if prefill else ""


def _source_list_context(request: Request) -> dict[str, Any]:
    return {
        "request": request,
        "sources": available_data_sources(
            request.app.state.data_sources, request.app.state.service_state.config
        ),
    }


def _source_list_partial(request: Request, *, error: str | None = None, status_code: int = 200):
    context = _source_list_context(request)
    context["error"] = error
    return _partial(request, "partials/source_list.html", context, status_code=status_code)


def _legacy_location(request: Request, default: str) -> str:
    tab = request.query_params.get("tab", "")
    target = _LEGACY_TABS.get(tab, default)
    source = request.query_params.get("source", "").strip()
    if source:
        path, separator, fragment = target.partition("#")
        query_separator = "&" if "?" in path else "?"
        path = f"{path}{query_separator}{urlencode({'source': source})}"
        target = f"{path}#{fragment}" if separator else path
    return target


@router.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/ui/workspace", status_code=307)


@router.get("/ui", response_class=HTMLResponse, include_in_schema=False)
def ui_legacy():
    return RedirectResponse("/ui/workspace", status_code=307)


@router.get("/ui/workspace", response_class=HTMLResponse, include_in_schema=False)
def workspace_ui(request: Request):
    tab = request.query_params.get("tab", "").strip()
    if tab in _LEGACY_TABS:
        return RedirectResponse(_legacy_location(request, "/ui/workspace"), status_code=307)
    sources = available_data_sources(
        request.app.state.data_sources, request.app.state.service_state.config
    )
    return _render(
        request,
        "workspace.html",
        context={
            "active_page": "workspace",
            "recent_result": _recent_result(request),
            "readiness": _workspace_readiness(request, sources),
        },
    )


@router.get("/ui/sources", response_class=HTMLResponse, include_in_schema=False)
def sources_ui(request: Request):
    return _sources_page(request)


@router.get("/ui/enroll", response_class=HTMLResponse, include_in_schema=False)
def enroll_ui(request: Request):
    prefill = _job_prefill(request, "enroll")
    source_param = request.query_params.get("source", "").strip()
    return _enroll_page(
        request,
        job_id=request.query_params.get("job"),
        source_id=source_param or (prefill.source_id if prefill else None),
        prefill=prefill,
    )


def _analyze_page(
    request: Request,
    *,
    source_id: str | None = None,
    job_id: str | None = None,
    error: str | None = None,
    status_code: int = 200,
    prefill: Any = None,
) -> Any:
    state = request.app.state.service_state
    sources = available_data_sources(request.app.state.data_sources, state.config)
    source = _page_source(request, sources, source_id)
    files: list[dict[str, str]] = []
    file_total = 0
    inventory_error: str | None = None
    if source is not None:
        try:
            files, file_total = source_audio_choices(
                request.app.state.data_sources, str(source["id"]), probe=DurationProbe()
            )
        except (KeyError, OSError, ValueError, sqlite3.DatabaseError) as exc:
            inventory_error = str(exc)
    operation = _analysis_operation(request) or (prefill.operation if prefill else "")
    primary_job = _stored_job(request, job_id) if job_id else None
    # A redirect from the import panel names the file it just staged, so the picker
    # opens on that file instead of the alphabetically first one in the source.
    requested_file = request.query_params.get("file", "").strip()
    if requested_file and prefill is None:
        prefill = AnalyzeJobConfig(
            source_id=str(source["id"]) if source else "",
            relative_path=requested_file,
            operation=operation or "identify",
        )
    return _render(
        request,
        "analyze.html",
        context={
            "active_page": _ANALYSIS_NAV_KEYS.get(operation, "analyze"),
            "selected_source": source,
            "analysis_files": files,
            "analysis_file_total": file_total,
            "analysis_operation": operation,
            "analysis_operations": _ANALYSIS_OPERATIONS,
            "analysis_speakers": _verifiable_speakers(request),
            # The effective pipeline metric, so the form preselects the metric a
            # run will actually score with instead of offering an opaque
            # "Automatic" that resolves to this value at submit time.
            "analysis_metric": state.config.search.metric,
            # Import controls, and whether the URL form is offered at all. The
            # panel is server-rendered from the live configuration, so an
            # operator who has not enabled URL import never sees the field.
            "import_enabled": state.config.api.import_enabled,
            "import_url_enabled": (
                state.config.api.import_enabled and state.config.api.import_url_enabled
            ),
            "import_max_mb": round(state.config.api.max_upload_bytes / (1024 * 1024), 1),
            # The stored configuration of the job named by ``?edit=``, so the
            # form opens with the file and parameters the previous run used.
            "analysis_prefill": prefill,
            "edit_job_id": _edit_job_id(request, prefill),
            # The job the operator last started, so the result renders on this
            # page instead of sending them to /ui/jobs: running one operation is
            # usually a step in a series on the same recording.
            "job": primary_job,
            "region_jobs": _region_jobs(request, "analyze", primary_job),
            "region_id": _ANALYSIS_JOB_REGION,
            "error": error or inventory_error,
            "unusable_notice": _unusable_source_notice(request, sources, source_id, source),
            # ``imported`` is the landing notice for a file just staged by the import
            # panel, so the operator sees why the screen changed under them.
            "notice": _msg(request, "notice.analysis_queued")
            if request.query_params.get("notice") == "queued"
            else _msg(request, "imp.done")
            if request.query_params.get("notice") == "imported"
            else "",
        },
        status_code=status_code,
    )


@router.get("/ui/analyze", response_class=HTMLResponse, include_in_schema=False)
def analyze_ui(request: Request):
    prefill = _job_prefill(request, "analyze")
    source_param = request.query_params.get("source", "").strip()
    return _analyze_page(
        request,
        job_id=request.query_params.get("job"),
        source_id=source_param or (prefill.source_id if prefill else None),
        prefill=prefill,
    )


def _seconds_label(value: float, t: Any) -> str:
    """One duration bound as locale-aware text, e.g. ``30 sn`` or ``2 dk``."""
    if value >= 60:
        return f"{value / 60:g} {t('unit.minute')}"
    return f"{value:g} {t('unit.second')}"


def _duration_bucket_label(bucket: dict[str, Any], t: Any) -> str:
    low = _seconds_label(float(bucket["fromSeconds"]), t)
    if bucket["toSeconds"] is None:
        return f"{low}+"
    return f"{low} – {_seconds_label(float(bucket['toSeconds']), t)}"


def _size_bucket_label(bucket: dict[str, Any]) -> str:
    low = _bytes(bucket["fromBytes"])
    if bucket["toBytes"] is None:
        return f"{low}+"
    return f"{low} – {_bytes(bucket['toBytes'])}"


def _histogram_chart_payload(
    section: dict[str, Any], label_builder: Any, title: str, count_label: str
) -> dict[str, Any]:
    """Chart.js-ready labels and counts for one histogram.

    Everything text-like is localized server-side, so the progressive
    enhancement in ``app.js`` needs no catalogue keys of its own.
    """
    buckets = section["histogram"]
    return {
        "labels": [label_builder(bucket) for bucket in buckets],
        "counts": [int(bucket["count"]) for bucket in buckets],
        "title": title,
        "countLabel": count_label,
    }


#: Subfolders per page on the source-analysis drill-down. The list renders as
#: a compact multi-column grid, so one page holds a few columns' worth of slim
#: rows; a longer corpus gets pager controls instead of an endless wall.
ANALYSIS_FOLDERS_PER_PAGE = 36


def _pagination(
    *,
    path: str,
    page: int,
    total_count: int,
    per_page: int,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pager state: a clamped page plus page links, for any filtered list.

    Links carry the caller's ``scope`` (``source``/``path`` for the subfolder
    drill-down, ``q``/``letter`` for the catalog) so paging never loses the filter
    that produced the list. The numbered window always keeps the first and last
    page reachable and collapses a gap to an ellipsis, and an out-of-range request
    clamps to the nearest real page instead of showing an empty list.
    """
    total_pages = max(1, -(-total_count // per_page))
    page = min(max(1, page), total_pages)

    def href(target: int) -> str:
        query: dict[str, Any] = dict(scope or {})
        if target > 1:
            query["page"] = target
        return f"{path}?{urlencode(query)}"

    window: list[int | None]
    if total_pages <= 7:
        window = list(range(1, total_pages + 1))
    else:
        wanted = sorted({1, total_pages, *range(max(1, page - 2), min(total_pages, page + 2) + 1)})
        window = []
        previous = 0
        for value in wanted:
            if previous and value - previous > 1:
                window.append(None)
            window.append(value)
            previous = value
    entries = [
        {"kind": "ellipsis"}
        if value is None
        else {
            "kind": "page",
            "label": str(value),
            "href": href(value),
            "current": value == page,
        }
        for value in window
    ]
    return {
        "page": page,
        "totalPages": total_pages,
        "totalCount": total_count,
        "perPage": per_page,
        "prevHref": href(page - 1) if page > 1 else "",
        "nextHref": href(page + 1) if page < total_pages else "",
        # Named "entries", not "items": Jinja would resolve dict ``items`` to
        # the built-in method instead of the key.
        "entries": entries,
    }


def _folder_pagination(source_id: str, subpath: str, page: int, total_count: int) -> dict[str, Any]:
    """Pager state for the subfolder list, scoped to the current drill-down."""
    return _pagination(
        path="/ui/source-analysis",
        page=page,
        total_count=total_count,
        per_page=ANALYSIS_FOLDERS_PER_PAGE,
        scope={"source": source_id, "path": subpath},
    )


def _analysis_breadcrumbs(root_label: str, source_id: str, subpath: str) -> list[dict[str, str]]:
    """Breadcrumb trail from the whole source down to the scanned subfolder."""
    crumbs = [{"name": root_label, "path": ""}]
    accumulated: list[str] = []
    for part in subpath.split("/") if subpath else []:
        accumulated.append(part)
        crumbs.append({"name": part, "path": "/".join(accumulated)})
    for crumb in crumbs:
        query = urlencode({"source": source_id, "path": crumb["path"]})
        crumb["href"] = f"/ui/source-analysis?{query}"
    return crumbs


def _source_analysis_page(request: Request, *, status_code: int = 200) -> Any:
    """Distributions and registration cut-off hit-rates for one folder source.

    The scan is the same header probe the registry's stats use, run on request:
    it is fast enough for interactive use and always reflects the folder as it
    is now, not as it was when the source was last refreshed. The optional
    ``path`` parameter scopes the scan to one subfolder, which is how the
    folder drill-down navigates: every link rescans only the clicked subtree.
    """
    state = request.app.state.service_state
    sources = available_data_sources(request.app.state.data_sources, state.config)
    source = _page_source(request, sources)
    summary: dict[str, Any] | None = None
    thresholds: dict[str, Any] | None = None
    folder_only_notice = False
    analysis_error: str | None = None
    subfolders: list[Any] = []
    breadcrumbs: list[dict[str, str]] = []
    folder_pager: dict[str, Any] | None = None
    subfolder_total = 0
    subpath = ""
    if source is not None and source.get("sourceType") not in {"folder", "library"}:
        folder_only_notice = True
    elif (
        source is not None
        and not source.get("managed", True)
        and not Path(str(source["path"])).is_dir()
    ):
        # The built-in library store can be enabled before anything was ever
        # stored; that is an empty corpus, not a broken source. A managed
        # folder that vanished still raises and surfaces as an error notice.
        summary = summarize_recording_distributions(RecordingMeasures())
    elif source is not None:
        try:
            subpath = normalize_subpath(request.query_params.get("path", ""))
            ensure_allowed_data_path(source["path"], state.config.api.allowed_data_roots)
            pattern = (
                request.app.state.data_sources.speaker_pattern(str(source["id"]))
                if source.get("managed", True)
                else None
            )
            root = Path(source["path"])
            # One probe for the scan and the subfolder list: both walk the same
            # tree, so sharing it means each header is read once, not twice.
            probe = DurationProbe()
            measures = collect_recording_measures(root, pattern, subpath=subpath, probe=probe)
            summary = summarize_recording_distributions(measures)
            effective = state.config.enrollment.effective_audio_config(state.config.audio)
            thresholds = evaluate_registration_thresholds(
                measures,
                min_file_duration_seconds=effective.min_file_duration_seconds,
                min_file_size_bytes=effective.min_file_size_bytes,
                max_duration_seconds=effective.max_duration_seconds,
                over_duration_policy=effective.over_duration_policy,
                analysis_window_origin=effective.analysis_window_origin,
                analysis_window_seconds=effective.analysis_window_seconds,
            )
            subfolder_scan = list_subfolders(root, pattern, subpath=subpath, probe=probe)
            subfolder_total = len(subfolder_scan)
            requested_page = request.query_params.get("page", "1").strip()
            try:
                requested_page_number = int(requested_page)
            except ValueError:
                requested_page_number = 1
            folder_pager = _folder_pagination(
                str(source["id"]), subpath, requested_page_number, subfolder_total
            )
            start = (folder_pager["page"] - 1) * ANALYSIS_FOLDERS_PER_PAGE
            subfolders = subfolder_scan[start : start + ANALYSIS_FOLDERS_PER_PAGE]
            breadcrumbs = _analysis_breadcrumbs(
                str(source.get("name") or source["path"]), str(source["id"]), subpath
            )
        except (KeyError, OSError, ValueError, sqlite3.DatabaseError) as exc:
            analysis_error = str(exc)
    locale = _request_locale(request)
    t = translator(locale)
    duration_chart = size_chart = combined_chart = None
    if summary is not None:
        duration_chart = _histogram_chart_payload(
            summary["duration"],
            lambda bucket: _duration_bucket_label(bucket, t),
            t("src_analysis.duration_chart_aria"),
            t("src.files"),
        )
        size_chart = _histogram_chart_payload(
            summary["size"],
            _size_bucket_label,
            t("src_analysis.size_chart_aria"),
            t("src.files"),
        )
        # One histogram box, two metrics: the payload carries both series and
        # app.js swaps the chart between them when the operator toggles.
        combined_chart = {
            "series": [
                {"key": "duration", **duration_chart},
                {"key": "size", **size_chart},
            ],
            "default": "duration",
        }
    unusable_notice = _unusable_source_notice(request, sources, None, source)
    context = {
        # The template stem uses an underscore while the panel key is hyphenated.
        "active_page": "source-analysis",
        "selected_source": source,
        "summary": summary,
        "thresholds": thresholds,
        "duration_chart": duration_chart,
        "size_chart": size_chart,
        "combined_chart": combined_chart,
        "subfolders": subfolders,
        "subfolder_total": subfolder_total,
        "folder_pager": folder_pager,
        "breadcrumbs": breadcrumbs,
        "folder_only_notice": folder_only_notice,
    }
    if request.headers.get("HX-Request"):
        # Drill-down navigation from a subfolder, breadcrumb, or pagination link:
        # only the region below the source picker swaps, so the picker keeps its
        # selection and the page never reloads. The scan notices repeat here
        # because the full-page notices live outside the swapped region.
        return _partial(
            request,
            "partials/source_analysis_content.html",
            {
                **context,
                "region_error": analysis_error,
                "region_unusable_notice": unusable_notice,
            },
            status_code=status_code,
        )
    return _render(
        request,
        "source_analysis.html",
        context={
            **context,
            "error": analysis_error,
            "unusable_notice": unusable_notice,
        },
        status_code=status_code,
    )


@router.get("/ui/source-analysis", response_class=HTMLResponse, include_in_schema=False)
def source_analysis_ui(request: Request):
    return _source_analysis_page(request)


def _tts_context(
    request: Request,
    *,
    text: str = "",
    error: str | None = None,
    payload: dict[str, Any] | None = None,
    audio_url: str | None = None,
    artifact_path: str | None = None,
) -> dict[str, Any]:
    values = _context(request, "tts")
    values.update(
        tts_enabled=bool(request.app.state.service_state.config.tts.enabled),
        tts_max_characters=request.app.state.service_state.config.tts.max_characters,
        tts_text=text,
        tts_error=error,
        tts_result=(payload or {}).get("synthesis"),
        tts_audio_url=audio_url,
        tts_artifact_path=artifact_path,
    )
    return values


def _tts_response(
    request: Request,
    *,
    text: str = "",
    error: str | None = None,
    payload: dict[str, Any] | None = None,
    audio_url: str | None = None,
    artifact_path: str | None = None,
    status_code: int = 200,
):
    """Render the synthesis page, or its result region alone for an HTMX form."""
    context = _tts_context(
        request,
        text=text,
        error=error,
        payload=payload,
        audio_url=audio_url,
        artifact_path=artifact_path,
    )
    name = "partials/tts_result.html" if request.headers.get("HX-Request") else "tts.html"
    return templates.TemplateResponse(
        request=request, name=name, context=context, status_code=status_code
    )


@router.get("/ui/tts", response_class=HTMLResponse, include_in_schema=False)
def tts_ui(request: Request):
    """Standalone synthesis page: text in, labelled synthetic audio out."""
    return _tts_response(request)


@router.post("/ui/tts", response_class=HTMLResponse, include_in_schema=False)
async def synthesize_ui(request: Request, text: Annotated[str, Form()] = ""):
    state = request.app.state.service_state
    if not state.config.tts.enabled:
        return _tts_response(
            request, text=text, error=_msg(request, "tts.error.disabled"), status_code=503
        )
    try:
        payload = await run_in_threadpool(
            run_inference,
            state,
            request.app.state.job_manager,
            InferenceRequest(operation="synthesize", path="", text=text),
        )
    except SynthesisBusyError as exc:
        return _tts_response(request, text=text, error=str(exc), status_code=409)
    except ModelUnavailableError as exc:
        return _tts_response(request, text=text, error=str(exc), status_code=503)
    except SpeakerRecognitionError as exc:
        return _tts_response(request, text=text, error=str(exc), status_code=422)
    audio_file = state.config.tts.output_directory / payload["artifacts"]["audioPath"]
    payload = with_playback(request.app.state.playback, payload, audio_file)
    return _tts_response(
        request,
        text=text,
        payload=payload,
        audio_url=f"/v1/playback/{payload['playbackToken']}",
        artifact_path=payload["artifacts"]["audioPath"],
    )


@router.get("/ui/jobs", response_class=HTMLResponse, include_in_schema=False)
def jobs_ui(request: Request):
    store = request.app.state.job_store
    jobs = store.list(30)
    job_id = request.query_params.get("job", "").strip()
    selected_job = (
        _annotate_card_actions(store.get(job_id) or request.app.state.job_manager.get(job_id))
        if job_id
        else request.app.state.job_manager.snapshot()
    )
    # The jobs screen lists every active job, so it is the one region without
    # a kind filter; the selected job (or the live snapshot) leads the list.
    display_jobs = _region_jobs(request, None, primary=selected_job)
    return _render(
        request,
        "jobs.html",
        context={
            "active_page": "jobs",
            "jobs": jobs,
            "selected_job": selected_job,
            "display_jobs": display_jobs,
            "notice": _msg(request, "notice.job_started")
            if request.query_params.get("notice") == "queued"
            else "",
        },
    )


@router.get("/ui/catalog", response_class=HTMLResponse, include_in_schema=False)
def catalog_ui(request: Request):
    # `speakersOnly` returns the speaker table alone for the live search. It is a
    # query flag rather than a separate route so the search, the Filter button and
    # the speaker links all address one endpoint with the same parameters.
    return _catalog_page(request, speakers_only=_query_flag(request, "speakersOnly"))


def _speaker_detail_page(request: Request, speaker_id: str) -> Any:
    """Render one enrolled speaker's provenance.

    The catalog's inline card answers "which references does this speaker hold".
    This page answers the rest: which recordings those references came from, the
    settings the run applied, and which recordings the run rejected. The two are
    separate surfaces because the catalog is a scan of the whole catalog and this
    is a single speaker's record.

    Everything here is a database read; the only filesystem touch is resolving
    whether a reference's recorded path still sits inside its registered source,
    which decides whether the path is a link or plain text.
    """
    state = request.app.state.service_state
    speaker_id = speaker_id.strip()
    try:
        with state.lease() as runtime:
            repository = runtime.repository
            try:
                record = repository.speaker_record(speaker_id)
            except SpeakerNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            model_key = runtime.embedder.model_key
            raw_references = repository.list_references(model_key, speaker_id, active_only=False)
            references = [serialize_reference(item) for item in raw_references]
            speaker_profiles = [
                profile
                for profile in repository.list_profiles(model_key)
                if profile.speaker_id == speaker_id
            ]
            profiles = [serialize_profile(profile, model_key) for profile in speaker_profiles]
            # A centroid-mode speaker keeps no reference rows, so its settings live
            # on the profile instead; both are read here so the page can show
            # whichever the speaker actually has. The settings come from the raw
            # record — the serialized payload serves the page's tables and the
            # v1 JSON, and does not carry the stored extraction config.
            newest_reference = max(raw_references, key=lambda item: item.internal_id, default=None)
            newest_reference_config = (
                newest_reference.extraction_config if newest_reference is not None else None
            )
            active_profile = next(
                (profile for profile in speaker_profiles if profile.model_key == model_key),
                speaker_profiles[0] if speaker_profiles else None,
            )
            stored_profile_config = (
                active_profile.extraction_config if active_profile is not None else None
            )
            runs = []
            for run in repository.list_runs_for_speaker(speaker_id):
                outcome = repository.list_run_outcome(run.id, speaker_id)
                runs.append(
                    {
                        "createdAt": run.created_at,
                        "sourceKind": run.source_kind,
                        "dataSourceName": run.data_source_name,
                        "modelKey": run.model_key,
                        "settings": run.settings,
                        "status": outcome.status if outcome else "",
                        "isNew": bool(outcome and outcome.is_new),
                        "fileCount": outcome.file_count if outcome else 0,
                        "speechDurationSeconds": (
                            outcome.speech_duration_seconds if outcome else None
                        ),
                    }
                )
            skipped = [
                {
                    "sourceName": warning.source_name,
                    "reason": warning.reason,
                    "createdAt": warning.created_at,
                }
                for warning in repository.list_run_warnings(speaker_id)
            ]
            current_config = extract_extraction_config(runtime.config)
            current_fingerprint = compute_fingerprint(current_config)
            # Held beyond the lease: the retained-audio probe and the source-root
            # lookup below only read configuration and the filesystem, neither of
            # which needs the runtime held open.
            config = runtime.config
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    # The settings the speaker actually holds: its newest reference's, or — for a
    # centroid-mode speaker that keeps no references — its profile's.
    stored_config = newest_reference_config
    if stored_config is None and stored_profile_config is not None:
        stored_config = stored_profile_config
    diff = extraction_config_diff(stored_config, current_config)
    settings = {
        "stored": stored_config,
        "currentFingerprint": current_fingerprint,
        "diff": diff,
        "mismatch": any(not item["matches"] for item in diff),
    }
    known_sources = _registered_source_roots(request, config, references)
    for reference in references:
        reference["pathState"] = _reference_path_state(reference, known_sources)
    playback = _reference_playback_links(references, known_sources)
    return _render(
        request,
        "speaker.html",
        context={
            # Reached from the catalog and from the enroll screen, so the panel
            # marks catalog as the entry the operator came through.
            "active_page": "catalog",
            "speaker": {
                "speakerId": record["external_id"],
                "displayName": record["display_name"] or record["external_id"],
                "speakerType": record["speaker_type"],
                "active": bool(record["active"]),
                "createdAt": record["created_at"],
            },
            "active_model_key": model_key,
            "profiles": profiles,
            "references": references,
            "runs": runs,
            "skipped": skipped,
            "settings": settings,
            "reference_playback": playback,
            "notice": _msg(request, "notice.speaker_restored")
            if request.query_params.get("notice") == "restored"
            else "",
        },
    )


def _reference_path_state(reference: dict[str, Any], roots: dict[str, str]) -> str:
    """Whether a reference's recorded path is still navigable: RESOLVED, MISSING,
    SOURCE_GONE or ABSENT.

    The path is a snapshot taken at enrolment, so the source may since have been
    removed and the file may have moved. Resolving it once here keeps the
    template a renderer and keeps the filesystem probe out of it.
    """
    relative = reference.get("sourceRelativePath")
    if not relative:
        return "ABSENT"
    root = roots.get(str(reference.get("dataSourceId") or ""))
    if not root:
        return "SOURCE_GONE"
    try:
        target = (Path(root) / relative).resolve()
        resolved_root = Path(root).resolve()
    except OSError:
        return "MISSING"
    if not target.is_relative_to(resolved_root) or not target.is_file():
        return "MISSING"
    return "RESOLVED"


def _registered_source_roots(
    request: Request, config: Any, references: list[dict[str, Any]]
) -> dict[str, str]:
    """Registered source id to root path, for the references that name one.

    A recorded path is only offered as a link when its source is still
    registered *and* the file is still there: the path is a snapshot taken at
    enrolment, so the tree may have moved or been deleted since. A dead link
    would send an operator to a 404 for a file they can no longer judge.
    """
    wanted = {
        str(reference["dataSourceId"]) for reference in references if reference.get("dataSourceId")
    }
    if not wanted:
        return {}
    try:
        sources = available_data_sources(request.app.state.data_sources, config)
    except (TypeError, ValueError, KeyError, OSError):
        return {}
    return {
        str(source["id"]): str(source["path"])
        for source in sources
        if str(source.get("id")) in wanted
    }


@router.get("/ui/speakers/{speaker_id}", response_class=HTMLResponse, include_in_schema=False)
def speaker_detail_ui(request: Request, speaker_id: str):
    return _speaker_detail_page(request, speaker_id)


@router.get("/ui/admin/settings", response_class=HTMLResponse, include_in_schema=False)
def admin_settings_ui(request: Request):
    return _settings_page(request)


@router.get("/ui/admin/settings/advanced", response_class=HTMLResponse, include_in_schema=False)
def admin_advanced_settings_ui(request: Request):
    """The advanced tab is gone: the whole schema now lives on the settings page.

    Kept as a redirect so bookmarks, the CHANGELOG and any saved `.gui-local.json`
    era link keep working, the same treatment the retired `?tab=` links get.
    """
    needle = request.query_params.get("filter", "").strip()
    target = f"/ui/admin/settings?filter={quote(needle)}" if needle else "/ui/admin/settings"
    return RedirectResponse(target, status_code=307)


@router.get("/ui/admin/benchmarks", response_class=HTMLResponse, include_in_schema=False)
def admin_benchmarks_ui(request: Request):
    return _admin_page(request, "benchmarks", prefill=_job_prefill(request, "benchmark"))


@router.get("/ui/admin/benchmarks/{run_id}", response_class=HTMLResponse, include_in_schema=False)
def admin_benchmark_detail_ui(request: Request, run_id: str):
    return _benchmark_detail_page(request, run_id)


@router.get("/ui/admin/system", response_class=HTMLResponse, include_in_schema=False)
def admin_system_ui(request: Request):
    return _admin_page(request, "system")


@router.get("/ui/partials/sources", include_in_schema=False)
def sources_partial(request: Request):
    return _source_list_partial(request)


@router.get("/ui/partials/sources/browse", include_in_schema=False)
def browse_sources_partial(
    request: Request,
    source_type: Annotated[str, Query(alias="sourceType")] = "folder",
    path: Annotated[str, Query()] = "",
):
    config = request.app.state.service_state.config
    roots = [item.expanduser().resolve() for item in config.api.allowed_data_roots]
    if source_type not in {"folder", "database"}:
        raise HTTPException(status_code=422, detail="sourceType must be folder or database")
    if not path.strip():
        entries = [
            {"name": root.name or str(root), "path": str(root), "kind": "directory"}
            for root in roots
        ]
        return _partial(
            request,
            "partials/source_browser.html",
            {
                "source_type": source_type,
                "current_path": None,
                "parent_path": None,
                "entries": entries,
            },
        )
    target = Path(path).expanduser().resolve()
    entries = []
    problem: str | None = None
    if not any(target == root or target.is_relative_to(root) for root in roots):
        problem = "Path is outside api.allowed_data_roots"
    elif not target.is_dir():
        problem = f"Directory does not exist: {target}"
    if problem is None:
        try:
            entries = directory_entries(target)
        except OSError as exc:
            problem = str(exc)
    if problem is not None:
        # Render the failure inside the browser partial so an editable path
        # swap shows feedback instead of an unhandled JSON error.
        return _partial(
            request,
            "partials/source_browser.html",
            {
                "source_type": source_type,
                "current_path": str(path),
                "parent_path": None,
                "entries": [],
                "error": problem,
            },
            status_code=422,
        )
    parent = None
    if all(target != root for root in roots):
        above = target.parent
        if any(above == root or above.is_relative_to(root) for root in roots):
            parent = str(above)
    return _partial(
        request,
        "partials/source_browser.html",
        {
            "source_type": source_type,
            "current_path": str(target),
            "parent_path": parent,
            "entries": entries,
        },
    )


@router.get("/ui/partials/sources/{source_id}/inventory", include_in_schema=False)
def source_inventory_partial(request: Request, source_id: str):
    state = request.app.state.service_state
    source = _find_source(request, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Data source was not found")
    try:
        if source_id == "active-database":
            items = database_inventory(state.config.paths.database.expanduser())
        elif source.get("managed", True):
            ensure_allowed_data_path(source["path"], state.config.api.allowed_data_roots)
            items = request.app.state.data_sources.inventory(source_id, probe=DurationProbe())
        else:
            items = []
    except (KeyError, OSError, ValueError, sqlite3.DatabaseError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _partial(
        request,
        "partials/source_inventory.html",
        {"items": items},
    )


@router.post("/ui/sources", response_class=HTMLResponse, include_in_schema=False)
def add_source_ui(
    request: Request,
    name: Annotated[str, Form()],
    path: Annotated[str, Form()],
    source_type: Annotated[str, Form()] = "folder",
    folder_layout: Annotated[str, Form()] = "auto",
    speaker_id_pattern: Annotated[str, Form()] = "",
):
    state = request.app.state.service_state
    if source_type not in {"folder", "database"}:
        error = "Kaynak türü folder veya database olmalı."
        if request.headers.get("HX-Request"):
            return _source_list_partial(request, error=error, status_code=422)
        return _sources_page(request, error=error, status_code=422)
    try:
        allowed_path = ensure_allowed_data_path(path, state.config.api.allowed_data_roots)
        request.app.state.data_sources.add(
            name,
            allowed_path,
            source_type,
            speaker_id_pattern=speaker_id_pattern.strip() or None,
            folder_layout=folder_layout if source_type == "folder" else None,
        )
    except (OSError, ValueError, sqlite3.DatabaseError) as exc:
        if request.headers.get("HX-Request"):
            return _source_list_partial(request, error=str(exc), status_code=422)
        return _sources_page(request, error=str(exc), status_code=422)
    if request.headers.get("HX-Request"):
        return _source_list_partial(request, status_code=201)
    return RedirectResponse("/ui/sources?notice=added", status_code=303)


def _source_edit_error(request: Request, message: str):
    if request.headers.get("HX-Request"):
        return _source_list_partial(request, error=message, status_code=422)
    return _sources_page(request, error=message, status_code=422)


@router.post("/ui/sources/{source_id}/update", response_class=HTMLResponse, include_in_schema=False)
def update_source_ui(
    request: Request,
    source_id: str,
    name: Annotated[str, Form()],
    path: Annotated[str, Form()],
    source_type: Annotated[str, Form()] = "folder",
    folder_layout: Annotated[str, Form()] = "auto",
    speaker_id_pattern: Annotated[str, Form()] = "",
):
    state = request.app.state.service_state
    if source_type not in {"folder", "database"}:
        return _source_edit_error(request, "Kaynak türü folder veya database olmalı.")
    try:
        current = request.app.state.data_sources.get(source_id, enabled_only=False)
        allowed_path = ensure_allowed_data_path(path, state.config.api.allowed_data_roots)
        pattern = speaker_id_pattern.strip() or None
        # Only pass the fields that actually changed, so a name-only edit does not
        # re-scan the folder: ``DataSourceRegistry.update`` refreshes whenever a
        # path, type, layout or pattern change is submitted.
        request.app.state.data_sources.update(
            source_id,
            name=name,
            path=allowed_path if str(allowed_path) != current["path"] else None,
            source_type=source_type if source_type != current["sourceType"] else None,
            speaker_id_pattern=pattern,
            pattern_changed=(current.get("speakerIdPattern") or None) != pattern,
            folder_layout=folder_layout if source_type == "folder" else None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Data source was not found") from exc
    except (OSError, ValueError, sqlite3.DatabaseError) as exc:
        return _source_edit_error(request, str(exc))
    if request.headers.get("HX-Request"):
        return _source_list_partial(request)
    return RedirectResponse("/ui/sources?notice=updated", status_code=303)


@router.post("/ui/sources/{source_id}/refresh", include_in_schema=False)
def refresh_source_ui(request: Request, source_id: str):
    try:
        request.app.state.data_sources.update(source_id, refresh=True)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Data source was not found") from exc
    except (OSError, ValueError, sqlite3.DatabaseError) as exc:
        return _source_edit_error(request, str(exc))
    if request.headers.get("HX-Request"):
        return _source_list_partial(request)
    return RedirectResponse("/ui/sources?notice=updated", status_code=303)


@router.post("/ui/sources/{source_id}/toggle", include_in_schema=False)
def toggle_source_ui(request: Request, source_id: str):
    try:
        source = request.app.state.data_sources.get(source_id, enabled_only=False)
        updated = request.app.state.data_sources.update(
            source_id, enabled=not bool(source.get("enabled", False))
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Data source was not found") from exc
    if request.headers.get("HX-Request"):
        return _partial(
            request,
            "partials/source_row.html",
            {"request": request, "source": updated},
        )
    return RedirectResponse("/ui/sources?notice=updated", status_code=303)


@router.post("/ui/sources/{source_id}/delete", include_in_schema=False)
def delete_source_ui(request: Request, source_id: str):
    try:
        request.app.state.data_sources.delete(source_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Data source was not found") from exc
    if request.headers.get("HX-Request"):
        return _source_list_partial(request)
    return RedirectResponse("/ui/sources?notice=deleted", status_code=303)


@router.post("/ui/catalog/speakers/{speaker_id}/rename", include_in_schema=False)
def rename_catalog_speaker(
    request: Request,
    speaker_id: str,
    display_name: Annotated[str, Form()],
):
    try:
        with request.app.state.service_state.lease() as runtime:
            runtime.repository.update_display_name(speaker_id, display_name)
    except SpeakerNotFoundError as exc:
        return _catalog_page(request, error=str(exc), status_code=404)
    return RedirectResponse("/ui/catalog?notice=updated", status_code=303)


@router.post("/ui/catalog/speakers/{speaker_id}/tag", include_in_schema=False)
def tag_catalog_speaker(
    request: Request,
    speaker_id: str,
    speaker_type: Annotated[str, Form()],
):
    try:
        with request.app.state.service_state.lease() as runtime:
            runtime.repository.set_speaker_type(speaker_id, speaker_type)
    except SpeakerNotFoundError as exc:
        return _catalog_page(request, error=str(exc), status_code=404)
    except ValueError as exc:
        return _catalog_page(request, error=str(exc), status_code=422)
    return RedirectResponse("/ui/catalog?notice=updated", status_code=303)


@router.post("/ui/catalog/speakers/{speaker_id}/delete", include_in_schema=False)
def delete_catalog_speaker(request: Request, speaker_id: str):
    try:
        with request.app.state.service_state.lease() as runtime:
            runtime.repository.delete_speaker(speaker_id)
            runtime.enrollment.rebuild_search_index()
    except SpeakerNotFoundError as exc:
        return _catalog_page(request, error=str(exc), status_code=404)
    return RedirectResponse("/ui/catalog?notice=deleted", status_code=303)


@router.post("/ui/catalog/speakers/{speaker_id}/restore", include_in_schema=False)
def restore_catalog_speaker(request: Request, speaker_id: str):
    try:
        with request.app.state.service_state.lease() as runtime:
            runtime.repository.restore_speaker(speaker_id)
            runtime.enrollment.rebuild_search_index()
    except SpeakerNotFoundError as exc:
        return _catalog_page(request, error=str(exc), status_code=404)
    # The speaker detail page offers the same action, and returning an operator to
    # the catalog after they read one record would throw away where they were.
    if _query_flag(request, "from"):
        return RedirectResponse(
            f"/ui/speakers/{quote(speaker_id)}?notice=restored", status_code=303
        )
    return RedirectResponse("/ui/catalog?includeInactive=1&notice=restored", status_code=303)


@router.post("/ui/catalog/speakers/{speaker_id}/purge", include_in_schema=False)
def purge_catalog_speaker(request: Request, speaker_id: str):
    """Hard-delete a speaker and every stored trace of it (erasure workflow).

    Offered only from a soft-deleted speaker's detail page, so the safe
    sequence is delete → review → purge. The rows, run history and retained
    reference audio are removed irreversibly; the catalog redirect reports
    the erasure notice.
    """
    try:
        with request.app.state.service_state.lease() as runtime:
            runtime.enrollment.purge_speaker(speaker_id)
    except SpeakerNotFoundError as exc:
        return _catalog_page(request, error=str(exc), status_code=404)
    return RedirectResponse("/ui/catalog?notice=purged", status_code=303)


@router.post("/ui/catalog/speakers/bulk", include_in_schema=False)
async def bulk_catalog_speakers(request: Request):
    form = await request.form()
    action = str(form.get("action", "delete"))
    speaker_ids = [str(item) for item in form.getlist("speaker_ids")]
    if action not in {"delete", "restore"} or not speaker_ids:
        return _catalog_page(
            request,
            error=_msg(request, "error.pick_operation_and_speakers"),
            status_code=422,
        )
    try:
        with request.app.state.service_state.lease() as runtime:
            known = _known_speaker_ids(runtime)
            missing = [item for item in speaker_ids if item not in known]
            if missing:
                return _catalog_page(
                    request,
                    error=_msg(request, "error.unknown_speaker", names=", ".join(missing)),
                    status_code=404,
                )
            runtime.repository.set_speakers_active(speaker_ids, active=action == "restore")
            await run_in_threadpool(runtime.enrollment.rebuild_search_index)
    except SpeakerNotFoundError as exc:
        return _catalog_page(request, error=str(exc), status_code=404)
    notice = "restored" if action == "restore" else "deleted"
    return RedirectResponse(f"/ui/catalog?includeInactive=1&notice={notice}", status_code=303)


def _reference_playback_links(
    references: list[dict[str, Any]], roots: dict[str, str]
) -> list[dict[str, Any]]:
    """Playable source links for a speaker's references, for listen-and-judge.

    A reference plays when it still names a registered source *and* its file is
    still there — the recorded path is a snapshot from enrolment time. Each
    entry carries the data-source audio URL and the reference's speech range
    (seconds), so the control can seek the original file instead of playing a
    copy of it. References without a resolvable path are left out, so the
    template can say so rather than offering a dead control.
    """
    links: list[dict[str, Any]] = []
    for reference in references:
        relative = reference.get("sourceRelativePath")
        source_id = str(reference.get("dataSourceId") or "")
        if not relative or not source_id:
            continue
        root = roots.get(source_id)
        if not root:
            continue
        try:
            target = (Path(root) / relative).resolve()
            resolved_root = Path(root).resolve()
        except OSError:
            continue
        if not target.is_relative_to(resolved_root) or not target.is_file():
            continue
        segments = reference.get("speechSegments") or []
        links.append(
            {
                "label": reference.get("sourceName") or relative,
                "url": f"/v1/data-sources/{source_id}/audio?{urlencode({'path': relative})}",
                "seek": float(segments[0][0]) if segments else 0.0,
                "end": float(segments[-1][1]) if segments else None,
            }
        )
    return links


def _speaker_playback_links(
    request: Request, config: Any, speaker_ids: set[str]
) -> dict[str, list[dict[str, Any]]]:
    """Playable source links per speaker, resolved live from the catalog.

    Only speakers with at least one resolvable reference appear, so callers can
    say "no linked recording" instead of rendering an empty player.
    """
    found: dict[str, list[dict[str, Any]]] = {}
    wanted = {item.strip() for item in speaker_ids if item.strip() and item.strip() != "—"}
    if not wanted:
        return found
    try:
        with request.app.state.service_state.lease() as runtime:
            model_key = runtime.embedder.model_key
            references: list[dict[str, Any]] = []
            for speaker_id in sorted(wanted):
                references.extend(
                    serialize_reference(item)
                    for item in runtime.repository.list_references(model_key, speaker_id)
                )
    except Exception:  # noqa: BLE001 - a missing control must not fail the page
        return found
    roots = _registered_source_roots(request, config, references)
    for speaker_id in sorted(wanted):
        entries = _reference_playback_links(
            [item for item in references if str(item.get("speakerId")) == speaker_id], roots
        )
        if entries:
            found[speaker_id] = entries
    return found


@pass_context
def _speaker_playback(context: Any, speaker_id: Any) -> list[dict[str, Any]]:
    """Playable source links for a speaker, resolved at render time.

    Job results are stored once and rendered many times, so their playback
    controls are resolved from the live catalog here rather than frozen into
    the stored payload — a source registered after the job ran still plays.
    """
    if not speaker_id:
        return []
    spk = str(speaker_id).strip()
    if not spk or spk == "—":
        return []
    request = context.get("request")
    if not request:
        return []
    try:
        config = request.app.state.service_state.config
        return _speaker_playback_links(request, config, {spk}).get(spk, [])
    except Exception:  # noqa: BLE001 - a missing control must not fail the page
        return []


templates.env.filters["speaker_playback"] = _speaker_playback


def _union_root(groups: dict[str, set[str]], speaker_id: str) -> str:
    """Find or create the component a speaker belongs to, keyed by its first member."""
    for root, members in groups.items():
        if speaker_id in members:
            return root
    groups[speaker_id] = {speaker_id}
    return speaker_id


def _known_speaker_ids(runtime: Any) -> set[str]:
    """Every speaker id in the catalog, including inactive ones.

    Catalog mutations validate their target ids against this set so an
    unknown or retired id fails fast instead of corrupting the profile store.
    """
    return {
        str(row["external_id"]) for row in runtime.repository.list_speakers(include_inactive=True)
    }


def _reference_counts(runtime: Any) -> dict[str, int]:
    """Reference counts keyed by speaker id for the current embedding model.

    The tables and the merge decisions must count references the same way, so
    both read the current model's profiles rather than the per-model totals
    the speaker rows carry.
    """
    return {
        profile.speaker_id: int(profile.reference_count)
        for profile in runtime.repository.list_profiles(runtime.embedder.model_key)
    }


def _merge_selection_weights(runtime: Any) -> tuple[int, float, float]:
    """The selection arguments both merge paths share, read from one place."""
    enrollment = runtime.enrollment.config
    return (
        enrollment.max_active_references,
        enrollment.quality_selection_weight,
        enrollment.diversity_selection_weight,
    )


def _merge_redirect() -> RedirectResponse:
    """Back to the duplicate report, which is where the merge was decided."""
    return RedirectResponse("/ui/catalog?duplicates=1&notice=merged", status_code=303)


@router.post("/ui/catalog/duplicates/merge-selected", include_in_schema=False)
async def merge_selected_duplicates(request: Request):
    """Merge the ticked matches, grouping the ones that share a speaker.

    Each ticked row is one similarity edge. Overlapping rows are collected into a
    component and merged once, because merging is destructive: absorbing one
    speaker deletes it, so merging A into B and then C into B would fail on the
    second step. The surviving speaker of each component is the one with the most
    references, which is the same rule the detector uses to name a canonical.
    """
    form = await request.form()
    state = request.app.state.service_state
    if not state.config.speaker_management.dedup_enabled or not state.config.search.enabled:
        return _catalog_page(
            request, error=_msg(request, "error.duplicates_disabled"), status_code=409
        )
    edges = [str(item).split("|", 1) for item in form.getlist("pair") if str(item).count("|") == 1]
    if not edges:
        return _catalog_page(
            request,
            error=_msg(request, "error.pick_a_duplicate_match"),
            status_code=422,
        )
    try:
        with state.lease() as runtime:
            known = _known_speaker_ids(runtime)
            missing = sorted(
                {speaker for edge in edges for speaker in edge if speaker not in known}
            )
            if missing:
                return _catalog_page(
                    request,
                    error=_msg(request, "error.unknown_speaker", names=", ".join(missing)),
                    status_code=404,
                )
            reference_counts = _reference_counts(runtime)
            groups: dict[str, set[str]] = {}
            for first, second in edges:
                root = _union_root(groups, first)
                other = _union_root(groups, second)
                if root != other:
                    groups[root].update(groups.pop(other))
            limit, quality, diversity = _merge_selection_weights(runtime)

            def _merge_groups() -> None:
                for members in groups.values():
                    ordered = sorted(
                        members,
                        key=lambda speaker_id: (
                            -reference_counts.get(speaker_id, 0),
                            speaker_id,
                        ),
                    )
                    merge_cluster(
                        runtime.repository,
                        DuplicateCluster(
                            members=ordered,
                            canonical_id=ordered[0],
                            component_score=0.0,
                        ),
                        max_active_references=limit,
                        quality_weight=quality,
                        diversity_weight=diversity,
                    )
                runtime.enrollment.rebuild_search_index()

            # Merging rewrites the catalog and the search index; neither may run
            # on the event loop.
            await run_in_threadpool(_merge_groups)
    except SpeakerNotFoundError as exc:
        return _catalog_page(request, error=str(exc), status_code=404)
    except ValueError as exc:
        return _catalog_page(request, error=str(exc), status_code=422)
    return _merge_redirect()


@router.post("/ui/catalog/duplicates/auto-merge", include_in_schema=False)
def auto_merge_duplicates(request: Request):
    """Merge every cluster the cross-check found, re-detecting it first.

    The check is re-run rather than trusting the ids the form carried: the page
    may have been left open while the catalog changed underneath it.
    """
    state = request.app.state.service_state
    management = state.config.speaker_management
    if not management.dedup_enabled or not state.config.search.enabled:
        return _catalog_page(
            request, error=_msg(request, "error.duplicates_disabled"), status_code=409
        )
    try:
        with state.lease() as runtime:
            profiles = runtime.repository.list_profiles(runtime.embedder.model_key)
            references = runtime.repository.list_references(runtime.embedder.model_key)
            clusters, _suggestions = detect_duplicates(
                profiles, references, runtime.search, management
            )
            if clusters:
                limit, quality, diversity = _merge_selection_weights(runtime)
                for cluster in clusters:
                    merge_cluster(
                        runtime.repository,
                        cluster,
                        max_active_references=limit,
                        quality_weight=quality,
                        diversity_weight=diversity,
                    )
                runtime.enrollment.rebuild_search_index()
    except SpeakerNotFoundError as exc:
        return _catalog_page(request, error=str(exc), status_code=404)
    except ValueError as exc:
        return _catalog_page(request, error=str(exc), status_code=422)
    return _merge_redirect()


@router.post(
    "/ui/catalog/speakers/{speaker_id}/references/{reference_id}/delete",
    include_in_schema=False,
)
def delete_catalog_reference(request: Request, speaker_id: str, reference_id: int):
    try:
        with request.app.state.service_state.lease() as runtime:
            runtime.enrollment.remove_reference(speaker_id, reference_id)
    except (EnrollmentValidationError, SpeakerNotFoundError) as exc:
        return _catalog_page(request, error=str(exc), status_code=422)
    return RedirectResponse(
        f"/ui/catalog?includeInactive=1&speaker={quote_plus(speaker_id)}", status_code=303
    )


@router.post("/ui/admin/settings", include_in_schema=False)
async def apply_admin_settings(request: Request):
    """Validate, apply or save the whole configuration, as the button asked.

    One endpoint serves both tiers, so an administrator can change a promoted key and a
    grouped key in a single submission; the retired two-tab screen could not express
    that, because only one tab's form was ever on the page.

    Validation always runs first and the typed values survive a rejection, so a single
    wrong number in one section does not cost the rest of the form. Applying rebuilds
    the service tree (models reload), which is why "validate" exists as a separate
    action; validate reports how many keys would change, so the administrator can size
    the edit before choosing to trigger the rebuild the notice warns about. With HTMX
    the region swaps back in place with the outcome notice; without JavaScript the
    redirect follows the PRG pattern.
    """
    form = await request.form()
    state = request.app.state.service_state
    hx_request = bool(request.headers.get("HX-Request"))
    action = str(form.get("action", "apply")).strip() or "apply"
    needle = str(form.get("filter", "")).strip()

    def fail(message: str, *, status_code: int = 422, values: dict[str, Any] | None = None) -> Any:
        if hx_request:
            return _settings_region(request, error=message, values=values, status_code=status_code)
        return _settings_page(request, error=message, values=values, status_code=status_code)

    if action not in _ADVANCED_ACTIONS:
        return fail(_msg(request, "error.unknown_settings_action"))
    try:
        rendered = [value for value in form.getlist("_rendered") if isinstance(value, str)]
        merged = merge_advanced_form(state.config, form, rendered=rendered if needle else None)
    except (TypeError, ValueError) as exc:
        return fail(_config_error(exc))
    try:
        candidate = ApplicationConfig.model_validate(merged)
    except ValidationError as exc:
        return fail(_config_error(exc), values=merged)
    changed = _config_diff_count(candidate, state.config)
    if action != "validate":
        try:
            # state.apply builds a whole new service tree (model reload); it must not
            # run on the event loop or every request, health check and SSE stream
            # stalls for the duration.
            await run_in_threadpool(state.apply, candidate)
            request.app.state.job_manager.set_limits(
                max_shared_jobs=candidate.api.max_concurrent_jobs,
                max_writer_jobs=candidate.api.max_writer_jobs,
            )
            if action == "save":
                save_local_config(candidate)
        except Exception as exc:
            return fail(_config_error(exc), status_code=503, values=merged)
    notice = _msg(request, f"notice.{_ADVANCED_ACTIONS[action]}", changed=changed)
    if hx_request:
        return _settings_region(request, notice=notice)
    redirect = f"/ui/admin/settings?notice={_ADVANCED_ACTIONS[action]}&changed={changed}"
    if needle:
        redirect = f"{redirect}&filter={quote(needle)}"
    return RedirectResponse(redirect, status_code=303)


@router.post("/ui/admin/settings/advanced", include_in_schema=False)
async def apply_admin_advanced_settings(request: Request):
    """The retired advanced tab: the same handler as the page it merged into."""
    return await apply_admin_settings(request)


_BENCHMARK_JOB_REGION = "benchmark-job-region"


def _run_ui_benchmark(app: Any, dataset_path: str, options: dict[str, Any], handle: Any) -> None:
    """Run one dashboard benchmark after the response and finish its job."""

    handle.claim_ownership()
    state = app.state.service_state
    manager = app.state.job_manager
    try:
        warnings: list[str] = []
        if dataset_path == "__builtin_smoke__":
            report = run_builtin_smoke_benchmark(state.config, manager, options, handle=handle)
        else:
            generated: Path | None = None
            try:
                manifest, generated, warnings = resolve_benchmark_manifest(
                    state.config, app.state.data_sources, dataset_path, scope=options.get("scope")
                )
            except (KeyError, OSError, ValueError) as exc:
                handle.fail(str(exc))
                return
            try:
                if not manifest.is_file() or manifest.suffix.lower() != ".csv":
                    handle.fail("A readable CSV datasetPath is required")
                    return
                report = execute_benchmark(state.config, manager, manifest, options, handle=handle)
            finally:
                if generated is not None:
                    generated.unlink(missing_ok=True)
        result: dict[str, Any] = {"report": report, "datasetPath": dataset_path}
        if warnings:
            result["warnings"] = warnings
        handle.set_result(result)
    except Exception as exc:  # background failures are reported by JobHandle
        handle.fail(str(exc))
    finally:
        manager.finish(handle.job_id)


@router.post("/ui/admin/benchmarks/run", response_class=HTMLResponse, include_in_schema=False)
async def start_benchmark_ui(request: Request, background_tasks: BackgroundTasks):
    form = await request.form()
    dataset_path = str(form.get("dataset_path", "")).strip()
    options: dict[str, Any] = {}
    for field, key in (
        ("metric", "metric"),
        ("similarity_threshold", "similarityThreshold"),
        ("margin", "margin"),
    ):
        value = str(form.get(field, "")).strip()
        if value:
            options[key] = value
    mode = str(form.get("mode", "full")).strip() or "full"
    hx_request = bool(request.headers.get("HX-Request"))

    def fail(message: str, status_code: int) -> Any:
        if hx_request:
            return _partial(
                request,
                "partials/job_region.html",
                {"region_id": _BENCHMARK_JOB_REGION, "region_error": message},
                status_code=status_code,
            )
        return _admin_page(request, "benchmarks", error=message, status_code=status_code)

    if not dataset_path:
        return fail(_msg(request, "error.pick_benchmark_dataset"), 422)
    if mode == "sample":
        scope: dict[str, Any] = {"mode": "sample"}
        for field, key in (
            ("min_duration_seconds", "minDurationSeconds"),
            ("max_duration_seconds", "maxDurationSeconds"),
            ("min_size_bytes", "minSizeBytes"),
        ):
            value = str(form.get(field, "")).strip()
            if value:
                scope[key] = value
        limit_kind = str(form.get("limit_kind", "per_speaker")).strip()
        if limit_kind:
            scope["limitKind"] = limit_kind
        limit_value = str(form.get("limit_value", "")).strip()
        if limit_value:
            scope["limitValue"] = limit_value
        strategy = str(form.get("sample_strategy", "alphabetical")).strip()
        if strategy:
            scope["strategy"] = strategy
        try:
            validate_scope(scope)
        except (TypeError, ValueError) as exc:
            return fail(str(exc), 422)
        options["scope"] = scope
    config = BenchmarkJobConfig(dataset_path=dataset_path, options=options)
    try:
        handle = _launch_benchmark(request, background_tasks, config)
    except JobBusyError:
        return fail(_busy_message(request), 409)
    if hx_request:
        primary_snap = handle.snapshot()
        return _partial(
            request,
            "partials/job_region.html",
            {
                "region_id": _BENCHMARK_JOB_REGION,
                "job": primary_snap,
                "region_jobs": _region_jobs(request, "benchmark", primary_snap),
            },
        )
    return RedirectResponse(
        f"/ui/admin/benchmarks?job={handle.job_id}&notice=benchmark_queued",
        status_code=303,
    )


@router.post("/ui/admin/benchmarks/{run_id}/delete", include_in_schema=False)
def delete_admin_benchmark(request: Request, run_id: str):
    from sa_app.benchmark import delete_benchmark_run

    if not delete_benchmark_run(
        request.app.state.service_state.config.benchmark.history_directory, run_id
    ):
        return _admin_page(
            request, "benchmarks", error=_msg(request, "error.benchmark_not_found"), status_code=404
        )
    return RedirectResponse("/ui/admin/benchmarks?notice=benchmarks_deleted", status_code=303)


@router.post("/ui/admin/benchmarks/{run_id}/restore", include_in_schema=False)
def restore_admin_benchmark(request: Request, run_id: str):
    from sa_app.benchmark import restore_benchmark_run

    if not restore_benchmark_run(
        request.app.state.service_state.config.benchmark.history_directory, run_id
    ):
        return _admin_page(
            request, "benchmarks", error=_msg(request, "error.benchmark_not_found"), status_code=404
        )
    return RedirectResponse("/ui/admin/benchmarks?notice=benchmarks_restored", status_code=303)


@router.post("/ui/enroll", response_class=HTMLResponse, include_in_schema=False)
async def start_enrollment_ui(request: Request, background_tasks: BackgroundTasks):
    form = await request.form()
    source_id = str(form.get("source_id", "")).strip()
    hx_request = bool(request.headers.get("HX-Request"))

    def fail(message: str, status_code: int = 422) -> Any:
        """Reject the run, in place for HTMX and as a full page otherwise.

        An HTMX rejection swaps the result region rather than the page, so the
        error is read next to the form that caused it and the operator keeps the
        scope and filters they had already chosen to retry with.
        """
        if hx_request:
            return _partial(
                request,
                "partials/job_region.html",
                {
                    "region_id": _ENROLL_JOB_REGION,
                    "region_error": message,
                    "region_jobs": _region_jobs(request, "enroll"),
                },
                status_code=status_code,
            )
        return _enroll_page(request, source_id=source_id, error=message, status_code=status_code)

    if not source_id:
        return fail(_msg(request, "error.pick_a_source"))

    source = _find_source(request, source_id, require_managed=True, require_enabled=True)
    if source is None:
        return fail(_msg(request, "error.enroll_unsupported"))
    try:
        # The inventory walks the whole source tree and probes audio headers;
        # that must not run on the event loop.
        inventory = await run_in_threadpool(_source_inventory, request, source)
        selection = str(form.get("selection", "all"))
        if selection not in {"all", "count", "selected"}:
            raise ValueError("Geçerli bir konuşmacı seçimi gönderin.")
        requested_ids = [str(value) for value in form.getlist("speaker_ids")]
        if selection == "selected" and not requested_ids:
            raise ValueError("En az bir konuşmacı seçin.")
        limit = 0
        if selection == "count":
            raw_limit = str(form.get("limit", "")).strip()
            limit = int(raw_limit) if raw_limit else 0
            if limit < 1:
                raise ValueError("Sınır pozitif bir tam sayı olmalı.")
        gsm_mode = str(form.get("gsm_mode", "roles"))
        if source.get("folderLayout") == "gsm" and gsm_mode not in {"roles", "split"}:
            raise ValueError("Geçerli bir GSM kayıt modu seçin.")
        payload: dict[str, Any] = {
            "selection": selection,
            "speakerIds": requested_ids,
            "limit": limit,
            "fixedChannelIndex": None,
            "gsmMode": gsm_mode,
        }
        raw_channel = str(form.get("fixed_channel_index", "")).strip()
        if raw_channel:
            payload["fixedChannelIndex"] = int(raw_channel)
        if selection == "all":
            total = len(inventory)
        elif selection == "count":
            total = min(limit, len(inventory))
        else:
            available_ids = {str(item.get("speakerId")) for item in inventory}
            total = len(available_ids.intersection(requested_ids))
        if not total:
            total = int(source.get("stats", {}).get("speakerCount", 0) or 0)
    except (TypeError, ValueError, KeyError, OSError, sqlite3.DatabaseError) as exc:
        return fail(str(exc))

    config = EnrollJobConfig(
        source_id=source_id,
        selection=selection,
        speaker_ids=requested_ids,
        limit=limit,
        fixed_channel_index=payload["fixedChannelIndex"],
        gsm_mode=gsm_mode,
    )
    try:
        handle = _launch_enroll(request, background_tasks, config, total=total)
    except JobBusyError:
        return fail(_busy_message(request), 409)
    if hx_request:
        # The card lands in the result region under the form and streams itself
        # to a terminal result there, so the screen stays put.
        primary_snap = handle.snapshot()
        return _partial(
            request,
            "partials/job_region.html",
            {
                "region_id": _ENROLL_JOB_REGION,
                "job": primary_snap,
                "region_jobs": _region_jobs(request, "enroll", primary_snap),
            },
        )
    # No JavaScript: fall back to the redirect, but to this page rather than
    # /ui/jobs. The job card renders inline here too, under the form that
    # started it.
    return RedirectResponse(
        f"/ui/enroll?source={source_id}&job={handle.job_id}&notice=queued", status_code=303
    )


@router.post("/ui/enroll/filters", include_in_schema=False)
async def save_enrollment_filters_ui(request: Request):
    """Save or clear the record-filter quick set of a managed folder source.

    The quick set lives on the registry record, so enrollment runs started from
    either the UI or the JSON API inherit it. With HTMX the region swaps back
    in place with the outcome notice; without JavaScript the redirect follows
    the PRG pattern the other mutating screens use.
    """
    form = await request.form()
    source_id = str(form.get("source_id", "")).strip()
    hx_request = bool(request.headers.get("HX-Request"))
    source = _find_source(request, source_id, require_managed=True, require_enabled=True)

    def fail(message: str) -> Any:
        if hx_request:
            return _enroll_filters_region(request, source_id, error=message, status_code=422)
        return _enroll_page(request, source_id=source_id, error=message, status_code=422)

    if source is None or source.get("sourceType") != "folder":
        return fail(_msg(request, "error.enroll_unsupported"))
    if str(form.get("reset", "")).strip() == "1":
        request.app.state.data_sources.set_record_filters(source_id, None)
        if hx_request:
            return _enroll_filters_region(
                request, source_id, notice=_msg(request, "notice.filters_reset")
            )
        return RedirectResponse(
            f"/ui/enroll?source={source_id}&notice=filters_reset", status_code=303
        )
    try:
        filters = _record_filters_from_form(form)
    except ValueError:
        return fail(_msg(request, "error.filters_invalid"))
    except ValidationError as exc:
        return fail(_config_error(exc))
    try:
        request.app.state.data_sources.set_record_filters(source_id, filters)
    except KeyError:
        return fail(_msg(request, "error.enroll_unsupported"))
    if hx_request:
        return _enroll_filters_region(
            request, source_id, notice=_msg(request, "notice.filters_saved")
        )
    return RedirectResponse(
        f"/ui/enroll?source={quote_plus(source_id)}&notice=filters_saved", status_code=303
    )


@router.post("/ui/partials/enroll/filter-preview", include_in_schema=False)
async def enroll_filter_preview_partial(request: Request):
    """HTMX fragment predicting the effect of the quick set currently in the form.

    Computed like the JSON analysis endpoint — filters over the global audio
    configuration, then the enrollment folds on top — so the numbers match what
    a run started with these filters would do.
    """
    form = await request.form()
    source_id = str(form.get("source_id", "")).strip()
    state = request.app.state.service_state
    config = state.config
    source = _find_source(request, source_id, require_managed=True, require_enabled=True)
    if source is None or source.get("sourceType") != "folder":
        return _partial(
            request,
            "partials/enroll_filter_preview.html",
            {"error": _msg(request, "enr.filters.preview_unavailable")},
        )
    try:
        filters = _record_filters_from_form(form) or RecordFilters()
        effective = config.enrollment.effective_audio_config(filters.apply_to(config.audio))
        ensure_allowed_data_path(source["path"], config.api.allowed_data_roots)
        # collect_recording_measures decodes audio headers for every recording
        # under the source; it must not run on the event loop.
        measures = await run_in_threadpool(
            collect_recording_measures,
            Path(source["path"]),
            request.app.state.data_sources.speaker_pattern(source_id),
        )
        evaluation = evaluate_registration_thresholds(
            measures,
            min_file_duration_seconds=effective.min_file_duration_seconds,
            min_file_size_bytes=effective.min_file_size_bytes,
            max_duration_seconds=effective.max_duration_seconds,
            over_duration_policy=effective.over_duration_policy,
            analysis_window_origin=effective.analysis_window_origin,
            analysis_window_seconds=effective.analysis_window_seconds,
        )
    except (
        TypeError,
        ValueError,
        KeyError,
        OSError,
        sqlite3.DatabaseError,
        ValidationError,
    ) as exc:
        return _partial(request, "partials/enroll_filter_preview.html", {"error": str(exc)})
    return _partial(
        request,
        "partials/enroll_filter_preview.html",
        {"evaluation": evaluation, "readable": len(measures.durations)},
    )


#: Pages an import form can be submitted from, and where each returns. Keeping the
#: allowlist here means the hidden ``return_to`` field is advisory: an unrecognised
#: value falls back to the analyse screen rather than letting a POST pick an
#: arbitrary render target.
_IMPORT_RETURN_TARGETS = frozenset({"analyze", "sources", "enroll"})


def _import_return_to(value: Any) -> str:
    """Normalise a form's ``return_to`` onto a known page, defaulting to analyse."""
    text = str(value or "").strip()
    return text if text in _IMPORT_RETURN_TARGETS else "analyze"


def _import_item(form: Any) -> str | None:
    """The validated speaker subfolder a form names, or ``None`` for a flat import.

    The enrol screen requires one (its import panel sends a ``speaker`` field) so the
    staged file becomes a speaker folder enrolment can read; the analyse and sources
    panels omit it and keep the flat, root-level import.
    """
    speaker = str(form.get("speaker", "")).strip()
    return import_item_name(speaker) if speaker else None


def _import_redirect(
    request: Request,
    source_id: str,
    relative_path: str,
    *,
    notice: str = "",
    return_to: str = "analyze",
) -> RedirectResponse:
    """Send the operator back to where they imported from.

    An import is *staged*, never analysed here: on the analyse screen the same form
    launches the run, which keeps one code path into a job so the operation/metric/
    speaker controls stay meaningful. From the sources screen the outcome is the
    source list itself, so the file shows up as an added item there instead of
    yanking the operator to a different screen. The enrol screen lands on the
    imports source with the new speaker folder ready to enrol, so it carries only
    the source (enrolment has no single-file control to preselect).
    """
    if return_to == "sources":
        query = {"notice": notice or "imported"}
        return RedirectResponse(f"/ui/sources?{urlencode(query)}", status_code=303)
    if return_to == "enroll":
        query = {"source": source_id}
        if notice:
            query["notice"] = notice
        return RedirectResponse(f"/ui/enroll?{urlencode(query)}", status_code=303)
    query = {"source": source_id, "file": relative_path}
    if notice:
        query["notice"] = notice
    return RedirectResponse(f"/ui/analyze?{urlencode(query)}", status_code=303)


def _import_reject(
    request: Request, message: str, *, status_code: int = 422, return_to: str = "analyze"
) -> HTMLResponse:
    """Render an import failure on the screen the form was submitted from.

    Re-rendering the whole page (rather than swapping a region) is the no-JS-correct
    choice: the file that failed to import has no region of its own to swap into.
    """
    if return_to == "sources":
        return _sources_page(request, error=message, status_code=status_code)
    if return_to == "enroll":
        return _enroll_page(request, error=message, status_code=status_code)
    return _analyze_page(request, error=message, status_code=status_code)


def _import_guard(
    request: Request, *, return_to: str = "analyze"
) -> tuple[Any, Path] | HTMLResponse:
    """Resolve the runtime and staging root, or render the refusal.

    ``paths.imports`` is checked against the data-root allowlist for the same reason
    the analyse screen checks it: an import staged outside the allowlist would be
    created and then refused by every run that tried to read it.
    """
    state = request.app.state.service_state
    config = state.config
    if not config.api.import_enabled:
        return _import_reject(
            request, _msg(request, "error.import_disabled"), status_code=409, return_to=return_to
        )
    root = Path(config.paths.imports)
    if config.api.import_requires_allowed_root:
        try:
            ensure_allowed_data_path(root, config.api.allowed_data_roots)
        except ValueError as exc:
            return _import_reject(request, str(exc), status_code=422, return_to=return_to)
    return state, root


@router.post("/ui/imports/upload", response_class=HTMLResponse, include_in_schema=False)
async def import_upload_ui(request: Request):
    form = await request.form()
    return_to = _import_return_to(form.get("return_to"))
    # A multipart field arrives as an UploadFile; anything else (a plain-text part, or
    # a string when the body was not multipart) is not a file at all.
    upload = form.get("audio")
    guard = _import_guard(request, return_to=return_to)
    if isinstance(guard, HTMLResponse):
        return guard
    state, root = guard
    # Starlette's UploadFile, not FastAPI's: the parser produces the Starlette base
    # and FastAPI's is a subclass of it, so the narrower isinstance would never match.
    if not isinstance(upload, StarletteUploadFile) or not upload.filename:
        return _import_reject(request, _msg(request, "error.import_no_file"), return_to=return_to)
    payload = await upload.read(state.config.api.max_upload_bytes + 1)
    if len(payload) > state.config.api.max_upload_bytes:
        return _import_reject(
            request, _msg(request, "error.import_too_large"), status_code=413, return_to=return_to
        )
    try:
        item = _import_item(form)
    except ImportRejectedError as exc:
        return _import_reject(request, str(exc), return_to=return_to)
    if return_to == "enroll" and item is None:
        return _import_reject(
            request, _msg(request, "error.import_no_speaker"), return_to=return_to
        )
    try:
        # The upload may be an unreadable container, and transcoding is blocking I/O:
        # keep it off the event loop.
        imported = await run_in_threadpool(
            stage_upload,
            request.app.state.data_sources,
            root,
            payload,
            filename=upload.filename,
            transcoder=create_transcoder(state.config.audio.transcoder),
            item=item,
        )
    except ImportRejectedError as exc:
        return _import_reject(request, str(exc), return_to=return_to)
    except (ModelUnavailableError, InvalidAudioError, ValueError) as exc:
        return _import_reject(request, str(exc), status_code=422, return_to=return_to)
    return _import_redirect(
        request,
        imported.source_id,
        imported.relative_path,
        notice="imported",
        return_to=return_to,
    )


@router.post("/ui/imports/url", response_class=HTMLResponse, include_in_schema=False)
async def import_url_ui(request: Request):
    form = await request.form()
    url = str(form.get("url", "")).strip()
    return_to = _import_return_to(form.get("return_to"))
    guard = _import_guard(request, return_to=return_to)
    if isinstance(guard, HTMLResponse):
        return guard
    state, root = guard
    if not state.config.api.import_url_enabled:
        return _import_reject(
            request,
            _msg(request, "error.import_url_disabled"),
            status_code=403,
            return_to=return_to,
        )
    if not url:
        return _import_reject(request, _msg(request, "error.import_no_url"), return_to=return_to)
    try:
        item = _import_item(form)
    except ImportRejectedError as exc:
        return _import_reject(request, str(exc), return_to=return_to)
    if return_to == "enroll" and item is None:
        return _import_reject(
            request, _msg(request, "error.import_no_speaker"), return_to=return_to
        )
    try:
        imported = await run_in_threadpool(
            fetch_url,
            request.app.state.data_sources,
            root,
            url,
            transcoder=create_transcoder(state.config.audio.transcoder),
            audio=state.config.audio,
            max_bytes=state.config.api.max_upload_bytes,
            timeout_seconds=state.config.api.import_url_timeout_seconds,
            max_duration_seconds=state.config.api.import_url_max_duration_seconds,
            item=item,
        )
    except (ImportRejectedError, DownloadRejectedError, ValueError) as exc:
        return _import_reject(request, str(exc), return_to=return_to)
    except (ModelUnavailableError, InvalidAudioError) as exc:
        return _import_reject(request, str(exc), status_code=422, return_to=return_to)
    return _import_redirect(
        request,
        imported.source_id,
        imported.relative_path,
        notice="imported",
        return_to=return_to,
    )


@router.post("/ui/analyze", response_class=HTMLResponse, include_in_schema=False)
async def start_analysis_ui(request: Request, background_tasks: BackgroundTasks):
    form = await request.form()
    source_id = str(form.get("source_id", "")).strip()
    relative_path = str(form.get("relative_path", "")).strip()
    operation = str(form.get("operation", "identify")).strip() or "identify"
    # A hidden control still submits, so a stale value from a previous pick on
    # the same form would otherwise reach an operation that ignores it. Dropping
    # it here keeps the stored job honest about what the run actually used.
    metric = str(form.get("metric", "")).strip() or None
    speaker_id = str(form.get("speaker_id", "")).strip() or None
    if not operation_reads_field(operation, "metric"):
        metric = None
    if not operation_reads_field(operation, "speaker_id"):
        speaker_id = None
    hx_request = bool(request.headers.get("HX-Request"))

    def fail(message: str, status_code: int) -> Any:
        """Reject the run, in place for HTMX and as a full page otherwise.

        An HTMX rejection swaps the result region rather than the page, so it is
        read next to the form that caused it and the operator keeps the file and
        parameters they had already chosen to retry with.
        """
        if hx_request:
            return _partial(
                request,
                "partials/job_region.html",
                {
                    "region_id": _ANALYSIS_JOB_REGION,
                    "region_error": message,
                    "region_jobs": _region_jobs(request, "analyze"),
                },
                status_code=status_code,
            )
        return _analyze_page(request, source_id=source_id, error=message, status_code=status_code)

    if not source_id or not relative_path:
        return fail(_msg(request, "error.pick_source_and_file"), 422)
    state = request.app.state.service_state
    source = _find_source(request, source_id, require_managed=True, require_enabled=True)
    if source is None:
        return fail(_msg(request, "error.analyze_unsupported"), 422)
    if operation not in ANALYSIS_OPERATIONS:
        return fail("Desteklenmeyen analiz işlemi.", 422)
    if operation == "verify":
        if not speaker_id:
            return fail(_msg(request, "error.verify_needs_speaker"), 422)
        # The select only offers enrolled speakers, but the page may have been
        # left open while the catalog changed underneath it.
        if speaker_id not in {item["speakerId"] for item in _verifiable_speakers(request)}:
            return fail(_msg(request, "error.verify_unknown_speaker"), 422)
    try:
        ensure_allowed_data_path(source["path"], state.config.api.allowed_data_roots)
        request.app.state.data_sources.resolve_audio(source_id, relative_path)
    except (KeyError, OSError, ValueError) as exc:
        return fail(str(exc), 422)
    config = AnalyzeJobConfig(
        source_id=source_id,
        relative_path=relative_path,
        operation=operation,
        metric=metric,
        speaker_id=speaker_id,
    )
    try:
        handle = _launch_analysis(request, background_tasks, config)
    except JobBusyError:
        return fail(_busy_message(request), 409)
    except JobLimitError:
        return fail(_limit_message(request), 429)
    if hx_request:
        # The card lands in the result region under the form and streams itself
        # to a terminal result there, so the screen stays put.
        primary_snap = handle.snapshot()
        return _partial(
            request,
            "partials/job_region.html",
            {
                "region_id": _ANALYSIS_JOB_REGION,
                "job": primary_snap,
                "region_jobs": _region_jobs(request, "analyze", primary_snap),
            },
        )
    # No JavaScript: fall back to the redirect, but to this page rather than
    # /ui/jobs. The job card renders inline here too, and `operation` keeps the
    # picker on the operation that was just run.
    return RedirectResponse(
        f"/ui/analyze?source={source_id}&operation={operation}&job={handle.job_id}&notice=queued",
        status_code=303,
    )


def _sanitize_csv_cell(value: Any) -> Any:
    if isinstance(value, str):
        stripped = value.lstrip()
        if stripped and stripped[0] in {"=", "+", "-", "@", "\t", "\r"}:
            return f"'{value}"
    return value


@router.get("/ui/jobs/{job_id}/export.csv", include_in_schema=False)
def export_job_csv(request: Request, job_id: str):
    job = request.app.state.job_store.get(job_id)
    result = job.get("result") if job else None
    if not isinstance(result, dict | list):
        raise HTTPException(status_code=404, detail="This job has no exportable result")

    output = io.StringIO()
    writer = csv.writer(output)
    speakers = result.get("speakers") if isinstance(result, dict) else None
    candidates = result.get("candidates") if isinstance(result, dict) else None
    if isinstance(speakers, list) and speakers:
        writer.writerow(
            ["speaker", "identity", "decision", "similarity", "candidate", "candidate_similarity"]
        )
        for speaker in speakers:
            if not isinstance(speaker, dict):
                continue
            speaker_candidates = speaker.get("candidates") or [{}]
            for candidate in speaker_candidates:
                candidate = candidate if isinstance(candidate, dict) else {}
                writer.writerow(
                    [
                        _sanitize_csv_cell(speaker.get("speakerLabel", "")),
                        _sanitize_csv_cell(speaker.get("identity") or ""),
                        _sanitize_csv_cell(speaker.get("decision", "")),
                        _sanitize_csv_cell(speaker.get("similarity", "")),
                        _sanitize_csv_cell(candidate.get("speakerId", "")),
                        _sanitize_csv_cell(candidate.get("similarity", "")),
                    ]
                )
    elif isinstance(candidates, list) and candidates:
        writer.writerow(["candidate", "similarity"])
        for candidate in candidates:
            if isinstance(candidate, dict):
                writer.writerow(
                    [
                        _sanitize_csv_cell(candidate.get("speakerId", "")),
                        _sanitize_csv_cell(candidate.get("similarity", "")),
                    ]
                )
    else:
        if isinstance(result, list):
            writer.writerow(["index", "value"])
            rows = ((index, value) for index, value in enumerate(result))
        else:
            writer.writerow(["key", "value"])
            rows = ((key, value) for key, value in result.items() if key != "audioUrl")
        for key, value in rows:
            if isinstance(value, dict | list):
                rendered_value = json.dumps(value, ensure_ascii=False)
            else:
                rendered_value = value
            writer.writerow([_sanitize_csv_cell(key), _sanitize_csv_cell(rendered_value)])
    return Response(
        output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="sesatlas-{job_id}.csv"'},
    )


@router.get("/ui/partials/jobs/{job_id}", include_in_schema=False)
def job_partial(request: Request, job_id: str):
    job = _stored_job(request, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job was not found")
    return _partial(
        request,
        "partials/job_detail.html",
        {"request": request, "job": job},
    )


@router.get("/ui/jobs/{job_id}/events", include_in_schema=False)
async def job_events(request: Request, job_id: str):
    store = request.app.state.job_store

    async def stream():
        previous: str | None = None
        for _ in range(600):
            if await request.is_disconnected():
                break
            job = store.get(job_id)
            if job is None:
                break
            encoded = json.dumps(job, ensure_ascii=False, sort_keys=True)
            if encoded != previous:
                yield f"event: job\ndata: {encoded}\n\n"
                previous = encoded
            if job.get("state") in {"completed", "failed", "cancelled"}:
                break
            await asyncio.sleep(1)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _api_rerun_target(config: ApiJobConfig, job_id: str) -> str:
    """The screen that shows a re-queued JSON API launch, by endpoint.

    Source-bound runs land back on their source's page like the UI's own
    re-runs; batch and phone-folder runs have no source page, so they land
    on the job history where the new job's card streams its result.
    """

    if isinstance(config, ApiProcessFileConfig):
        return (
            f"/ui/analyze?source={quote_plus(config.source_id)}"
            f"&operation={config.operation}&job={job_id}&notice=queued"
        )
    if isinstance(config, ApiDataSourceEnrollConfig):
        return f"/ui/enroll?source={quote_plus(config.source_id)}&job={job_id}&notice=queued"
    if isinstance(config, ApiBenchmarkConfig):
        return f"/ui/admin/benchmarks?job={job_id}&notice=benchmark_queued"
    return f"/ui/jobs?job={quote_plus(job_id)}&notice=queued"


@router.post("/ui/jobs/{job_id}/rerun", include_in_schema=False)
def rerun_job(request: Request, job_id: str, background_tasks: BackgroundTasks):
    """Re-run a finished job from its stored launch configuration.

    The configuration is validated again at this boundary — the store is a
    database, not a trusted memory of what a form once sent — and the same
    per-kind checks the form handlers apply run before a new job is queued,
    so a source deleted since the original run is refused here rather than
    failing in the background. Errors surface like the control actions: a
    plain status response, because a re-run that cannot start has no job to
    stream. A JSON API launch replays through the API's own machinery (see
    ``sa_app.api.reruns``) and lands back on the screen that shows it.
    """
    job = _stored_job(request, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job was not found")
    if job.get("state") not in {"completed", "failed", "cancelled"}:
        raise HTTPException(status_code=409, detail="Only finished jobs can be re-run")
    raw_config = job.get("config")
    if isinstance(raw_config, dict) and raw_config.get("via") == "api":
        try:
            api_config = parse_api_job_config(str(job.get("kind")), raw_config)
        except ValidationError as exc:
            raise HTTPException(
                status_code=422, detail=f"Stored run configuration is invalid: {exc}"
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        try:
            handle = prepare_api_rerun(
                api_config, app=request.app, background_tasks=background_tasks
            )
        except JobBusyError:
            raise HTTPException(status_code=409, detail=_busy_message(request)) from None
        except JobLimitError:
            raise HTTPException(status_code=429, detail=_limit_message(request)) from None
        return RedirectResponse(_api_rerun_target(api_config, handle.job_id), status_code=303)
    if job.get("kind") not in RERUNNABLE_KINDS:
        raise HTTPException(status_code=409, detail="This job has no re-runnable configuration")
    try:
        config = parse_job_config(str(job.get("kind")), job.get("config"))
    except ValidationError as exc:
        raise HTTPException(
            status_code=422, detail=f"Stored run configuration is invalid: {exc}"
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    state = request.app.state.service_state

    def usable_source(source_id: str) -> dict[str, Any] | None:
        return _find_source(request, source_id, require_managed=True, require_enabled=True)

    try:
        if isinstance(config, AnalyzeJobConfig):
            source = usable_source(config.source_id)
            if source is None:
                raise HTTPException(
                    status_code=409, detail="The source this job ran on is no longer available"
                )
            if config.operation == "verify" and (
                not config.speaker_id
                or config.speaker_id
                not in {item["speakerId"] for item in _verifiable_speakers(request)}
            ):
                raise HTTPException(
                    status_code=409,
                    detail="The speaker this job verified is no longer verifiable",
                )
            try:
                ensure_allowed_data_path(source["path"], state.config.api.allowed_data_roots)
                request.app.state.data_sources.resolve_audio(config.source_id, config.relative_path)
            except (KeyError, OSError, ValueError) as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            handle = _launch_analysis(request, background_tasks, config)
            return RedirectResponse(
                f"/ui/analyze?source={quote_plus(config.source_id)}"
                f"&operation={config.operation}&job={handle.job_id}&notice=queued",
                status_code=303,
            )
        if isinstance(config, EnrollJobConfig):
            if usable_source(config.source_id) is None:
                raise HTTPException(
                    status_code=409, detail="The source this job ran on is no longer available"
                )
            # The total starts at zero like a benchmark's does: the original
            # form computed it from a live inventory scan, and the enrollment
            # workflow sets the real total itself once it has walked the source.
            handle = _launch_enroll(request, background_tasks, config, total=0)
            return RedirectResponse(
                f"/ui/enroll?source={quote_plus(config.source_id)}"
                f"&job={handle.job_id}&notice=queued",
                status_code=303,
            )
        assert isinstance(config, BenchmarkJobConfig)
        handle = _launch_benchmark(request, background_tasks, config)
        return RedirectResponse(
            f"/ui/admin/benchmarks?job={handle.job_id}&notice=benchmark_queued",
            status_code=303,
        )
    except JobBusyError:
        raise HTTPException(status_code=409, detail=_busy_message(request)) from None
    except JobLimitError:
        raise HTTPException(status_code=429, detail=_limit_message(request)) from None


@router.post("/ui/jobs/{job_id}/{action}", include_in_schema=False)
def control_job(request: Request, job_id: str, action: str):
    if action not in {"pause", "resume", "stop"}:
        raise HTTPException(status_code=404, detail="Job action was not found")
    manager = request.app.state.job_manager
    active = manager.get(job_id)
    if active is None:
        raise HTTPException(status_code=409, detail="Job is not active")
    if not active.get("controllable", False):
        raise HTTPException(status_code=409, detail="This job does not support controls")
    if not getattr(manager, action)(job_id):
        raise HTTPException(status_code=409, detail="Job is not active")
    job = request.app.state.job_store.get(job_id) or manager.get(job_id)
    if request.headers.get("HX-Request") and job is not None:
        return _partial(
            request,
            "partials/job_detail.html",
            {"request": request, "job": job},
        )
    return RedirectResponse(f"/ui/jobs?job={quote_plus(job_id)}", status_code=303)


# point at the new path-based pages rather than preserving the old tab state.
@router.get("/ui/tools", response_class=HTMLResponse, include_in_schema=False)
def tools_legacy():
    return RedirectResponse("/ui/analyze", status_code=307)


@router.get("/ui/library", response_class=HTMLResponse, include_in_schema=False)
def library_legacy(request: Request):
    return RedirectResponse(_legacy_location(request, "/ui/enroll"), status_code=307)


@router.get("/ui/speakers", response_class=HTMLResponse, include_in_schema=False)
def speakers_legacy():
    return RedirectResponse("/ui/catalog", status_code=307)


@router.get("/ui/data", response_class=HTMLResponse, include_in_schema=False)
def data_legacy():
    return RedirectResponse("/ui/sources", status_code=307)


# Legacy presentation URLs remain redirects while downstream links age out.
@router.get("/ui/workspace.css", include_in_schema=False)
def workspace_css():
    return RedirectResponse("/ui/assets/app.css", status_code=307)


@router.get("/ui/theme.css", include_in_schema=False)
def theme_css():
    return RedirectResponse("/ui/assets/app.css", status_code=307)


@router.get("/ui/base.css", include_in_schema=False)
def base_css():
    return RedirectResponse("/ui/assets/app.css", status_code=307)


@router.get("/ui/library.css", include_in_schema=False)
def library_css():
    return RedirectResponse("/ui/assets/app.css", status_code=307)


@router.get("/ui/tools.css", include_in_schema=False)
def tools_css():
    return RedirectResponse("/ui/assets/app.css", status_code=307)


@router.get("/ui/theme.js", include_in_schema=False)
def theme_js():
    return RedirectResponse("/ui/assets/app.js", status_code=307)


@router.get("/ui/shared.js", include_in_schema=False)
def shared_js():
    return RedirectResponse("/ui/assets/app.js", status_code=307)


@router.get("/ui/lang/{locale}", include_in_schema=False)
def set_locale(request: Request, locale: str, next: str = "/ui/workspace"):
    """Persist the interface language and return to the page the operator came from.

    A plain link target rather than a form, so switching works with JavaScript
    disabled and the choice survives a reload without any client state.
    """
    selected = normalise_locale(locale)
    target = str(next or "/ui/workspace")
    # Only same-origin, absolute-path targets; never an external redirect.
    parsed = urlsplit(target)
    if (
        not target.startswith("/")
        or target.startswith("//")
        or target.startswith("/\\")
        or "\\" in target
        or parsed.netloc
        or parsed.scheme
    ):
        target = "/ui/workspace"
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(
        LOCALE_COOKIE, selected, max_age=60 * 60 * 24 * 365, samesite="lax", path="/"
    )
    return response


@router.get("/ui/logo", include_in_schema=False)
def project_logo():
    return FileResponse(PROJECT_LOGO, media_type="image/jpeg")


@router.get("/ui/settings", response_class=HTMLResponse, include_in_schema=False)
def configuration_ui():
    return RedirectResponse("/ui/admin/settings", status_code=307)


@router.get("/ui/architecture", response_class=HTMLResponse, include_in_schema=False)
def architecture_ui():
    return RedirectResponse("/ui/admin/system", status_code=307)


@router.get("/ui/dashboard", response_class=HTMLResponse, include_in_schema=False)
def dashboard_ui():
    return RedirectResponse("/ui/workspace", status_code=307)


@router.get("/ui/benchmark-details", response_class=HTMLResponse, include_in_schema=False)
def benchmark_details_ui(request: Request):
    run = request.query_params.get("run", "").strip()
    target = "/ui/admin/benchmarks"
    if run:
        target = f"{target}?{urlencode({'run': run})}"
    return RedirectResponse(target, status_code=307)
