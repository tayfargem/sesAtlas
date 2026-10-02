"""Record filtering and per-speaker sampling for benchmark manifests."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Literal

from sa_app.audio_duration import DurationProbe

SampleStrategy = Literal["longest", "median", "alphabetical"]

_STRATEGIES: tuple[SampleStrategy, ...] = ("longest", "median", "alphabetical")


def validate_scope(scope: dict[str, Any]) -> None:
    """Reject malformed scope options before any audio is probed."""
    mode = str(scope.get("mode", "full"))
    if mode not in {"full", "sample"}:
        raise ValueError(f"Unknown benchmark scope mode: {mode}")
    for key in ("minDurationSeconds", "maxDurationSeconds"):
        if scope.get(key) not in (None, "") and float(scope[key]) < 0:
            raise ValueError(f"{key} must be >= 0")
    if scope.get("minSizeBytes") not in (None, "") and int(scope["minSizeBytes"]) < 0:
        raise ValueError("minSizeBytes must be >= 0")
    if scope.get("samplesPerSpeaker") not in (None, "") and int(scope["samplesPerSpeaker"]) < 1:
        raise ValueError("samplesPerSpeaker must be >= 1")
    strategy = scope.get("strategy", "alphabetical")
    if strategy not in _STRATEGIES:
        raise ValueError(f"Unknown sample strategy: {strategy}")


def filter_rows(
    rows: list[dict[str, Any]],
    *,
    min_duration_seconds: float | None = None,
    max_duration_seconds: float | None = None,
    min_size_bytes: int | None = None,
    probe: DurationProbe | None = None,
) -> list[dict[str, Any]]:
    """Keep rows whose audio satisfies the enabled filters.

    Files that cannot be probed count as unreadable when a duration filter is
    set, and over-size/under-size files drop out via ``min_size_bytes``; a
    missing file is treated as failing the filter either way.
    """
    probe = probe or DurationProbe()
    kept: list[dict[str, Any]] = []
    for row in rows:
        path = Path(str(row["path"]))
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if min_size_bytes and size < min_size_bytes:
            continue
        duration = probe.duration(path)
        if min_duration_seconds or max_duration_seconds:
            if duration is None:
                continue
            if min_duration_seconds and duration < min_duration_seconds:
                continue
            if max_duration_seconds and duration > max_duration_seconds:
                continue
        kept.append(row)
    return kept


def sample_rows(
    rows: list[dict[str, Any]],
    *,
    per_speaker: int | None,
    strategy: SampleStrategy = "alphabetical",
    probe: DurationProbe | None = None,
) -> list[dict[str, Any]]:
    """Pick up to ``per_speaker`` rows for every speaker id.

    Selection happens independently per speaker after grouping, so a candidate
    cannot crowd another candidate out. ``None`` keeps every remaining row.
    """
    if per_speaker is None:
        return rows
    if per_speaker < 1:
        raise ValueError("per_speaker must be >= 1")
    probe = probe or DurationProbe()
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row.get("speaker_id") or row.get("expected_speaker") or "")].append(row)
    selected: list[dict[str, Any]] = []
    for speaker_id in sorted(groups):
        group = sorted(groups[speaker_id], key=lambda row: str(row["path"]))
        if len(group) <= per_speaker:
            selected.extend(group)
            continue
        if strategy == "alphabetical":
            chosen = group[:per_speaker]
        elif strategy == "longest":
            chosen = sorted(
                group,
                key=lambda row: (probe.duration(row["path"]) or -1.0, str(row["path"])),
                reverse=True,
            )[:per_speaker]
            chosen.sort(key=lambda row: str(row["path"]))
        elif strategy == "median":
            by_duration = sorted(
                group,
                key=lambda row: (probe.duration(row["path"]) or -1.0, str(row["path"])),
            )
            center = (len(by_duration) - per_speaker) // 2
            chosen = by_duration[center : center + per_speaker]
        else:  # pragma: no cover - validate_scope guards this
            raise ValueError(f"Unknown sample strategy: {strategy}")
        selected.extend(chosen)
    return selected
