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
    kind = str(scope.get("limitKind") or "per_speaker")
    if kind not in {"per_speaker", "max_files", "max_duration_seconds"}:
        raise ValueError(f"Unknown scope limit kind: {kind}")
    value = scope.get("limitValue") or scope.get("samplesPerSpeaker")
    if value not in (None, ""):
        numeric = float(str(value))
        if kind == "max_duration_seconds":
            if numeric <= 0:
                raise ValueError("max_duration_seconds limit must be > 0")
        elif numeric < 1:
            raise ValueError(f"{kind} limit must be >= 1")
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
        if min_size_bytes is not None and size < min_size_bytes:
            continue
        duration = probe.duration(path)
        if min_duration_seconds is not None or max_duration_seconds is not None:
            if duration is None:
                continue
            if min_duration_seconds is not None and duration < min_duration_seconds:
                continue
            if max_duration_seconds is not None and duration > max_duration_seconds:
                continue
        kept.append(row)
    return kept


def sample_rows(
    rows: list[dict[str, Any]],
    *,
    per_speaker: int | None = None,
    strategy: SampleStrategy = "alphabetical",
    limit_kind: str = "per_speaker",
    limit_value: float | None = None,
    probe: DurationProbe | None = None,
) -> list[dict[str, Any]]:
    """Pick a capped set of rows after grouping by speaker id.

    Each speaker's rows are first ordered by ``strategy``; then the limit kind
    decides how many of those survive: ``per_speaker`` keeps up to N per
    speaker (legacy path), ``max_files`` round-robins speakers until M rows are
    picked, and ``max_duration_seconds`` round-robins until the collected audio
    reaches a duration budget. ``limit_value=None`` keeps every row.
    """
    if limit_kind == "per_speaker" and limit_value is None and per_speaker is None:
        return rows
    if limit_kind == "per_speaker":
        effective = int(limit_value) if limit_value is not None else per_speaker
        if effective is None:
            return rows
        if effective < 1:
            raise ValueError("per_speaker limit must be >= 1")
        limit_value = float(effective)
    if limit_kind not in {"per_speaker", "max_files", "max_duration_seconds"}:
        raise ValueError(f"Unknown scope limit kind: {limit_kind}")
    if limit_kind != "per_speaker" and (limit_value is None or limit_value < 1):
        raise ValueError("limit value must be >= 1")
    probe = probe or DurationProbe()
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row.get("speaker_id") or row.get("expected_speaker") or "")].append(row)
    ordered: dict[str, list[dict[str, Any]]] = {}
    for speaker_id in sorted(groups):
        group = sorted(groups[speaker_id], key=lambda row: str(row["path"]))
        if strategy == "alphabetical":
            ordered[speaker_id] = group
        elif strategy == "longest":
            ordered[speaker_id] = sorted(
                group,
                key=lambda row: (probe.duration(row["path"]) or -1.0, str(row["path"])),
                reverse=True,
            )
        elif strategy == "median":
            ordered[speaker_id] = sorted(
                group,
                key=lambda row: (probe.duration(row["path"]) or -1.0, str(row["path"])),
            )
        else:  # pragma: no cover - validate_scope guards this
            raise ValueError(f"Unknown sample strategy: {strategy}")
    if limit_kind == "per_speaker":
        assert limit_value is not None
        effective = int(limit_value)
        selected: list[dict[str, Any]] = []
        for speaker_id in sorted(ordered):
            group = ordered[speaker_id]
            if strategy == "median" and len(group) > effective:
                center = (len(group) - effective) // 2
                selected.extend(group[center : center + effective])
            else:
                selected.extend(group[:effective])
        return selected
    assert limit_value is not None
    picked: list[dict[str, Any]] = []
    cursors = {speaker_id: 0 for speaker_id in ordered}
    total_duration = 0.0
    while True:
        progressed = False
        for speaker_id in sorted(ordered):
            index = cursors[speaker_id]
            if index >= len(ordered[speaker_id]):
                continue
            candidate = ordered[speaker_id][index]
            duration = probe.duration(candidate["path"]) or 0.0
            if limit_kind == "max_files" and len(picked) >= int(limit_value):
                return picked
            over_budget = (
                limit_kind == "max_duration_seconds"
                and picked
                and total_duration + duration > limit_value
            )
            if over_budget:
                continue
            picked.append(candidate)
            total_duration += duration
            cursors[speaker_id] += 1
            progressed = True
            if limit_kind == "max_duration_seconds" and total_duration >= limit_value:
                return picked
        if not progressed:
            return picked
