"""Guard: no source module may silently go unmeasured or untested.

The suite measures `src/` with `--cov` and writes `coverage.json` (both CI jobs and
`make coverage` do), so this module turns that data into a gate: every source module
must appear in the report, and a measured module must have at least one covered line.
Without a `coverage.json` there is nothing to check and the tests skip.

`PRE_EXISTING_GAPS` records the modules that are uncovered today. Shrink the set as
tests land; never extend it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPORT_PATH = ROOT / "coverage.json"
PACKAGES = ("sa_app", "sa_core", "sa_emotion", "sa_speaker", "sa_stt", "sa_tts")

#: Modules with no covered line today. Remove an entry when its tests land.
PRE_EXISTING_GAPS = frozenset(
    {
        "src/sa_app/benchmark/two_speaker.py",
        "src/sa_core/diarization/refine.py",
        "src/sa_speaker/cohort.py",
        "src/sa_speaker/embedding/redimnet2.py",
        "src/sa_speaker/enrollment/owner.py",
        "src/sa_stt/types.py",
    }
)


def _report_files() -> dict[str, Any]:
    if not REPORT_PATH.is_file():
        pytest.skip(f"{REPORT_PATH.name} not found; run `make coverage` to exercise this guard")
    return json.loads(REPORT_PATH.read_text(encoding="utf-8")).get("files", {})


def _source_files() -> set[str]:
    return {
        path.relative_to(ROOT).as_posix()
        for package in PACKAGES
        for path in (ROOT / "src" / package).rglob("*.py")
        if "__pycache__" not in path.parts
    }


def _counts(info: dict[str, Any]) -> tuple[int, int]:
    summary = info.get("summary", {})
    return int(summary.get("num_statements", 0)), int(summary.get("covered_lines", 0))


def test_every_source_module_appears_in_the_coverage_report():
    missing = sorted(_source_files() - set(_report_files()) - PRE_EXISTING_GAPS)

    assert not missing, (
        f"Unmeasured source modules: {missing}. Add tests for them, or list them in "
        "PRE_EXISTING_GAPS when they are known debt. Regenerate with `make coverage` "
        "first: a stale coverage.json fails this check too."
    )


def test_every_measured_source_module_has_a_covered_line():
    uncovered: set[str] = set()
    for name, info in _report_files().items():
        statements, covered = _counts(info)
        if statements > 0 and covered == 0:
            uncovered.add(name)

    assert not (uncovered - PRE_EXISTING_GAPS), (
        f"Source modules with no covered line: {sorted(uncovered - PRE_EXISTING_GAPS)}. "
        "Add tests, or justify the gap in the commit body."
    )


def test_pre_existing_gap_allowlist_has_no_stale_entries():
    files = _report_files()
    stale = sorted(
        name for name in PRE_EXISTING_GAPS if name in files and _counts(files[name])[1] > 0
    )

    assert not stale, f"PRE_EXISTING_GAPS entries that now have coverage: {stale}. Remove them."
