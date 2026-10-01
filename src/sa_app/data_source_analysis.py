"""Duration and size distribution analysis for folder data sources.

Registration (enrolment) crops and skips recordings through fixed cut-offs —
``min_file_duration_seconds``, ``min_file_size_bytes``, the
``hard_filter_min_seconds`` floor and the ``hard_filter_tail_seconds`` window.
Whether those values fit a corpus is an empirical question: a floor of 120
seconds silently discards a library whose calls are mostly 40 seconds long.
This module measures a folder source once (header probe per file, no decoding)
and reduces it to the distributions and cut-off hit-rates the operator needs to
pick sane values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from sa_app.audio_duration import DurationProbe
from sa_app.data_sources import AUDIO_SUFFIXES, resolve_speaker_id

#: Half-open ``[from, to)`` duration buckets in seconds; ``None`` means no
#: upper bound. The edges follow call-recording practice: sub-15s fragments,
#: short IVR bursts, then doubling windows up to long calls.
DURATION_BUCKETS: tuple[tuple[float, float | None], ...] = (
    (0.0, 15.0),
    (15.0, 30.0),
    (30.0, 60.0),
    (60.0, 120.0),
    (120.0, 300.0),
    (300.0, 600.0),
    (600.0, None),
)

#: Half-open ``[from, to)`` size buckets in bytes; ``None`` means no upper
#: bound. 16 kHz mono PCM grows ~32 KB per second, so these edges track the
#: duration buckets of typical telephony recordings.
SIZE_BUCKETS: tuple[tuple[int, int | None], ...] = (
    (0, 100 * 1024),
    (100 * 1024, 500 * 1024),
    (500 * 1024, 1024 * 1024),
    (1024 * 1024, 5 * 1024 * 1024),
    (5 * 1024 * 1024, 10 * 1024 * 1024),
    (10 * 1024 * 1024, None),
)

_PERCENTILES = ("p10", "p25", "p50", "p75", "p90")


@dataclass
class RecordingMeasures:
    """Per-file duration and size of one folder source, plus scan bookkeeping.

    ``durations``/``sizes`` hold one entry per readable audio file (same order),
    so distribution and cut-off views are computed from the same scan.
    """

    durations: list[float] = field(default_factory=list)
    sizes: list[int] = field(default_factory=list)
    file_count: int = 0
    unreadable_files: int = 0


def normalize_subpath(value: str | None) -> str:
    """Normalise a folder drill-down request to a safe relative path.

    Returns ``""`` for the source root. Backslashes, redundant separators and
    drive/current markers are collapsed, and any ``..`` segment is rejected so a
    request can never escape the source root (the same guarantee holds at the
    file-system level in :func:`_resolve_scan_root`).
    """
    cleaned = (value or "").replace("\\", "/").strip().strip("/")
    if not cleaned:
        return ""
    parts = [part for part in cleaned.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise ValueError("Subfolder path must stay within the data source")
    return "/".join(parts)


def _resolve_scan_root(root: Path, subpath: str | None) -> Path:
    """Return the directory a scoped scan should walk, validating it is safe."""
    resolved = root.expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError(f"Folder does not exist: {resolved}")
    subpath = normalize_subpath(subpath)
    if not subpath:
        return resolved
    scan_root = (resolved / subpath).resolve()
    if scan_root != resolved and resolved not in scan_root.parents:
        raise ValueError(f"Subfolder path must stay within the data source: {subpath}")
    if not scan_root.is_dir():
        raise ValueError(f"Folder does not exist: {scan_root}")
    return scan_root


def collect_recording_measures(
    root: Path,
    speaker_pattern: re.Pattern[str] | None = None,
    *,
    subpath: str | None = None,
    probe: DurationProbe | None = None,
) -> RecordingMeasures:
    """Probe every audio file under ``root`` (or one of its subfolders) and
    record duration and size.

    ``subpath`` restricts the scan to a subfolder of ``root`` and must stay
    within it. Follows the registry's stats rules: only known audio suffixes
    count, and when ``speaker_pattern`` is set, first-level folders it does not
    match are excluded entirely. Headers are read with :func:`soundfile.info`;
    files whose header cannot be read count toward ``file_count`` and
    ``unreadable_files`` only, without a duration or size entry — registration
    rejects them at load time, before any cut-off is consulted, so no skip
    decision sees them.

    ``probe`` lets a caller that also lists these durations share one read per
    file instead of probing the same tree twice.
    """
    resolved = root.expanduser().resolve()
    scan_root = _resolve_scan_root(resolved, subpath)
    reader = probe or DurationProbe()
    measures = RecordingMeasures()
    for path in sorted(scan_root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in AUDIO_SUFFIXES:
            continue
        relative = path.relative_to(resolved)
        if (
            len(relative.parts) > 1
            and resolve_speaker_id(relative.parts[0], speaker_pattern) is None
        ):
            continue
        measures.file_count += 1
        duration = reader.duration(path)
        if duration is None:
            measures.unreadable_files += 1
            continue
        measures.durations.append(duration)
        measures.sizes.append(path.stat().st_size)
    return measures


@dataclass
class Subfolder:
    """One clickable child folder of the folder being analysed."""

    #: Folder name as shown in the navigation list.
    name: str
    #: Path relative to the source root, POSIX-style, for drill-down links.
    path: str
    #: Number of audio files in this folder's subtree (matching the speaker
    #: pattern when one is set), regardless of header readability.
    file_count: int
    #: Total readable audio in this folder's subtree. ``None`` when no probe was
    #: supplied, which keeps this a navigation aid for callers that do not pay
    #: for a header read per file.
    duration_seconds: float | None = None


def list_subfolders(
    root: Path,
    speaker_pattern: re.Pattern[str] | None = None,
    *,
    subpath: str | None = None,
    probe: DurationProbe | None = None,
) -> list[Subfolder]:
    """Immediate child folders of the scanned folder, with their file counts.

    Uses the same inclusion rules as :func:`collect_recording_measures`, so the
    drill-down list never offers a folder whose files the scan itself would
    exclude. Counting walks each child's subtree once; ``probe`` reuses that same
    walk to read each header for a duration rather than adding a second traversal.
    """
    resolved = root.expanduser().resolve()
    scan_root = _resolve_scan_root(resolved, subpath)
    folders: list[Subfolder] = []
    for entry in sorted(p for p in scan_root.iterdir() if p.is_dir()):
        relative = entry.relative_to(resolved)
        if (
            len(relative.parts) == 1
            and resolve_speaker_id(relative.parts[0], speaker_pattern) is None
        ):
            continue
        files = [
            candidate
            for candidate in entry.rglob("*")
            if candidate.is_file() and candidate.suffix.lower() in AUDIO_SUFFIXES
        ]
        duration_seconds = None
        if probe is not None:
            total, _unreadable = probe.total(files)
            duration_seconds = total
        folders.append(
            Subfolder(
                name=entry.name,
                path=relative.as_posix(),
                file_count=len(files),
                duration_seconds=duration_seconds,
            )
        )
    return folders


def _percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {name: 0.0 for name in _PERCENTILES}
    array = np.asarray(values, dtype=np.float64)
    return {name: float(np.percentile(array, int(name[1:]))) for name in _PERCENTILES}


def _histogram(
    values: list[float],
    buckets: tuple[tuple[float, float | None], ...],
    low_key: str,
    high_key: str,
) -> list[dict[str, Any]]:
    counts = [0] * len(buckets)
    for value in values:
        for index, (low, high) in enumerate(buckets):
            if value >= low and (high is None or value < high):
                counts[index] += 1
                break
    return [
        {low_key: low, high_key: high, "count": count}
        for (low, high), count in zip(buckets, counts, strict=True)
    ]


def summarize_recording_distributions(measures: RecordingMeasures) -> dict[str, Any]:
    """Reduce a scan to summary stats and duration/size histograms."""
    readable = len(measures.durations)
    return {
        "fileCount": measures.file_count,
        "readableFiles": readable,
        "unreadableFiles": measures.unreadable_files,
        "totalDurationSeconds": round(sum(measures.durations), 3),
        "totalBytes": sum(measures.sizes),
        "duration": {
            "minSeconds": round(min(measures.durations), 3) if measures.durations else 0.0,
            "maxSeconds": round(max(measures.durations), 3) if measures.durations else 0.0,
            "meanSeconds": round(sum(measures.durations) / readable, 3) if readable else 0.0,
            "percentiles": _percentiles(measures.durations),
            "histogram": _histogram(
                measures.durations, DURATION_BUCKETS, "fromSeconds", "toSeconds"
            ),
        },
        "size": {
            "minBytes": min(measures.sizes) if measures.sizes else 0,
            "maxBytes": max(measures.sizes) if measures.sizes else 0,
            "meanBytes": round(sum(measures.sizes) / readable, 1) if readable else 0.0,
            "percentiles": _percentiles([float(value) for value in measures.sizes]),
            "histogram": _histogram(
                [float(value) for value in measures.sizes], SIZE_BUCKETS, "fromBytes", "toBytes"
            ),
        },
    }


def _hit_rate(values: list[float], predicate: Any) -> dict[str, Any]:
    """Count and share of readable files matching ``predicate``."""
    total = len(values)
    count = sum(1 for value in values if predicate(value))
    return {"count": count, "ratio": round(count / total, 4) if total else 0.0}


def evaluate_registration_thresholds(
    measures: RecordingMeasures,
    *,
    min_file_duration_seconds: float,
    min_file_size_bytes: int,
    max_duration_seconds: float,
    over_duration_policy: str,
    analysis_window_origin: str,
    analysis_window_seconds: float | None,
) -> dict[str, Any]:
    """Compare the scan against the cut-offs registration will actually apply.

    Takes the *effective* registration :class:`~sa_core.config.models.AudioConfig`
    (``EnrollmentConfig.effective_audio_config`` already folds the hard-filter
    floor and tail window into it), so the reported hit-rates are what an
    enrolment run over this source would skip, reject or crop.

    The window logic mirrors :meth:`AudioPreprocessor.preprocess
    <sa_core.audio.preprocessor.AudioPreprocessor.preprocess>` exactly: a window
    crops only when it is positive, and while it is active it takes precedence
    over the generic max-duration policy ("keep the last N seconds" must not
    reject a long recording first). ``overMaxDuration`` is therefore ``None``
    while a window is active — reporting a rejection that enrolment never
    performs would be worse than reporting nothing.
    """
    durations = measures.durations
    sizes = measures.sizes
    active_window = (
        analysis_window_seconds
        if analysis_window_origin in {"head", "tail"} and (analysis_window_seconds or 0.0) > 0
        else None
    )
    evaluation: dict[str, Any] = {
        "minFileDurationSeconds": min_file_duration_seconds,
        "skippedByMinDuration": _hit_rate(
            durations, lambda value: value < min_file_duration_seconds
        ),
        "minFileSizeBytes": min_file_size_bytes,
        "skippedByMinSize": _hit_rate(
            [float(value) for value in sizes], lambda value: value < min_file_size_bytes
        ),
        "maxDurationSeconds": max_duration_seconds,
        "overDurationPolicy": over_duration_policy,
        "overMaxDuration": None
        if active_window is not None
        else _hit_rate(durations, lambda value: value > max_duration_seconds),
        "analysisWindowOrigin": analysis_window_origin,
        "analysisWindowSeconds": analysis_window_seconds,
    }
    if active_window is not None:
        evaluation["shorterThanWindow"] = _hit_rate(durations, lambda value: value <= active_window)
        evaluation["croppedByWindow"] = _hit_rate(durations, lambda value: value > active_window)
    else:
        evaluation["shorterThanWindow"] = None
        evaluation["croppedByWindow"] = None
    return evaluation
