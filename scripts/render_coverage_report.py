#!/usr/bin/env python3
"""Render the coverage.py JSON report as the docs/operations coverage snapshot.

Reads ``coverage.json`` (produced by ``make coverage`` and by the Coverage CI
workflow) and writes ``COVERAGE.md`` plus ``COVERAGE.html`` into
``docs/operations/``: overall line coverage per package, then per-directory
tables with the worst-covered files first. The committed pages are a reviewed
snapshot; the Coverage workflow regenerates them as an artifact whenever the
tests or the source under test change (no auto-commit).
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

#: Same bands as scripts/coverage_summary.py and scripts/theme_htmlcov.py.
GREEN_BAND = 90.0
AMBER_BAND = 60.0


@dataclass(frozen=True)
class Entry:
    """One report row: a file, or a directory/package rollup."""

    name: str
    covered: int
    statements: int

    @property
    def percent(self) -> float:
        return 100.0 * self.covered / self.statements if self.statements else 100.0


@dataclass(frozen=True)
class PackageReport:
    """A package's rollup plus its directories, each with its worst-first files."""

    entry: Entry
    directories: list[tuple[Entry, list[Entry]]]


def _rollup(name: str, entries: list[Entry]) -> Entry:
    return Entry(
        name,
        sum(entry.covered for entry in entries),
        sum(entry.statements for entry in entries),
    )


def _worst_first(entries: list[Entry]) -> list[Entry]:
    return sorted(entries, key=lambda entry: (entry.percent, entry.name))


def collect(data: dict[str, Any]) -> list[PackageReport]:
    """Group the JSON report's file rows by package, then by directory inside it."""
    packages: dict[str, dict[str, list[Entry]]] = defaultdict(lambda: defaultdict(list))
    for name, info in data.get("files", {}).items():
        path = Path(name)
        parts = path.parts
        if parts[0] == "src" and len(parts) > 2:
            package, rel = parts[1], Path(*parts[2:])
        else:
            package, rel = parts[0], path
        summary = info.get("summary", {})
        statements = int(summary.get("num_statements", 0))
        covered = statements - int(summary.get("missing_lines", 0))
        # Top-level files sit in a section named after the package itself.
        parent = str(rel.parent)
        directory = parent if parent != "." else package
        packages[package][directory].append(Entry(str(rel), covered, statements))
    reports: list[PackageReport] = []
    for package, dirs in packages.items():
        files = [entry for entries in dirs.values() for entry in entries]
        directories = sorted(
            (
                (_rollup(directory, entries), _worst_first(entries))
                for directory, entries in dirs.items()
            ),
            key=lambda pair: (pair[0].percent, pair[0].name),
        )
        reports.append(PackageReport(_rollup(package, files), directories))
    reports.sort(key=lambda report: (report.entry.percent, report.entry.name))
    return reports


def _band(percent: float) -> str:
    if percent >= GREEN_BAND:
        return "good"
    if percent >= AMBER_BAND:
        return "fair"
    return "poor"


def render_markdown(reports: list[PackageReport], generated: str, branch_total: float) -> str:
    lines = [
        "# Test Coverage Report",
        "",
        f"Generated: {generated} — line coverage, worst first within each group.",
        f"Branch-aware total: {branch_total:.1f}%.",
        "Regenerate with `make coverage`; the Coverage CI workflow refreshes these pages",
        "as an artifact whenever the tests or the source under test change.",
        "",
        "Overall line coverage per package:",
        "",
        "| Package | Covered | Statements | Coverage |",
        "|---|---:|---:|---:|",
    ]
    lines += [
        f"| {report.entry.name} | {report.entry.covered} | {report.entry.statements} "
        f"| {report.entry.percent:.1f}% |"
        for report in reports
    ]
    for report in reports:
        lines += ["", f"## {report.entry.name} — {report.entry.percent:.1f}%"]
        for directory, files in report.directories:
            lines += [
                "",
                f"### {directory.name} — {directory.percent:.1f}%",
                "",
                "| File | Covered | Statements | Coverage |",
                "|---|---:|---:|---:|",
            ]
            lines += [
                f"| {entry.name} | {entry.covered} | {entry.statements} | {entry.percent:.1f}% |"
                for entry in files
            ]
    lines.append("")
    return "\n".join(lines)


_HTML_STYLE = """body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:60rem;
padding:0 1rem;color:#1f2430}
table{border-collapse:collapse;width:100%;margin:0.5rem 0 1rem}
th,td{text-align:left;padding:0.3rem 0.6rem;border-bottom:1px solid #d8dce6}
th{background:#f2f4f8}
td.num{font-variant-numeric:tabular-nums;font-weight:600}
.bar{background:#e6e9f0;height:0.8rem;border-radius:0.4rem;min-width:8rem}
.fill{height:100%;border-radius:0.4rem}
.fill.good{background:#2e9e5b}.fill.fair{background:#d99516}.fill.poor{background:#cc3d3d}
h2,h3{margin:1.2rem 0 0.2rem}
code{background:#f2f4f8;padding:0 0.3rem;border-radius:0.25rem}
"""


def _bar(percent: float) -> str:
    fill = f'<div class="fill {_band(percent)}" style="width:{percent:.1f}%"></div>'
    return f'<div class="bar">{fill}</div>'


def _html_table(rows: list[Entry], first_header: str) -> str:
    parts = [
        f"<table><tr><th>{first_header}</th><th>Covered</th><th>Statements</th>"
        "<th>Coverage</th><th></th></tr>"
    ]
    parts += [
        f"<tr><td>{escape(entry.name)}</td><td>{entry.covered}</td><td>{entry.statements}</td>"
        f'<td class="num">{entry.percent:.1f}%</td><td>{_bar(entry.percent)}</td></tr>'
        for entry in rows
    ]
    parts.append("</table>")
    return "".join(parts)


def render_html(reports: list[PackageReport], generated: str, branch_total: float) -> str:
    parts = [
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n',
        "<title>Test Coverage Report</title>\n",
        f"<style>{_HTML_STYLE}</style>\n</head>\n<body>\n",
        "<h1>Test Coverage Report</h1>\n",
        f"<p>Generated: {escape(generated)} — line coverage, worst first within each group. ",
        f"<code>green &ge; {GREEN_BAND:.0f}%</code>, <code>amber &ge; {AMBER_BAND:.0f}%</code>, ",
        "red below (same bands as <code>scripts/coverage_summary.py</code>). ",
        f"Branch-aware total: <code>{branch_total:.1f}%</code>. ",
        "Regenerate with <code>make coverage</code>.</p>\n",
        "<h2>Overall</h2>\n",
        _html_table([report.entry for report in reports], "Package"),
    ]
    for report in reports:
        parts.append(f"\n<h2>{escape(report.entry.name)} — {report.entry.percent:.1f}%</h2>\n")
        for directory, files in report.directories:
            parts.append(f"<h3>{escape(directory.name)} — {directory.percent:.1f}%</h3>\n")
            parts.append(_html_table(files, "File"))
    parts.append("</body>\n</html>\n")
    return "".join(parts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "report",
        nargs="?",
        default=ROOT / "coverage.json",
        type=Path,
        help="coverage.py JSON report (default: coverage.json in the repo root)",
    )
    parser.add_argument(
        "--out-dir",
        default=ROOT / "docs" / "operations",
        type=Path,
        help="directory that receives COVERAGE.md and COVERAGE.html",
    )
    args = parser.parse_args()
    if not args.report.is_file():
        print(f"{args.report} not found; run `make coverage` first.")
        return 1
    data = json.loads(args.report.read_text(encoding="utf-8"))
    reports = collect(data)
    if not reports:
        print(f"{args.report} contains no file coverage rows.")
        return 1
    generated = datetime.now().strftime("%Y-%m-%d %H:%M") + " (local)"
    branch_total = float(data.get("totals", {}).get("percent_covered", 0.0))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    markdown = render_markdown(reports, generated, branch_total)
    html = render_html(reports, generated, branch_total)
    (args.out_dir / "COVERAGE.md").write_text(markdown, encoding="utf-8")
    (args.out_dir / "COVERAGE.html").write_text(html, encoding="utf-8")
    total = _rollup("total", [report.entry for report in reports])
    print(
        f"Wrote {args.out_dir / 'COVERAGE.md'} and COVERAGE.html "
        f"({total.covered}/{total.statements} statements, {total.percent:.1f}% line coverage)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
