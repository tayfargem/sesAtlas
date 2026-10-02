#!/usr/bin/env python3
"""Print a per-package coverage summary from the coverage.py JSON report."""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path

_ANSI = {"green": "32", "yellow": "33", "orange": "38;5;208", "red": "31", "bold": "1"}


def _supports_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if not sys.stdout.isatty():
        return False
    try:  # Windows consoles need the colorama shim to interpret ANSI.
        import colorama

        colorama.init()
    except ImportError:
        pass
    return True


_USE_COLOR = _supports_color()


def _tint(text: str, color: str) -> str:
    return f"\033[{_ANSI[color]}m{text}\033[0m" if _USE_COLOR else text


def _percent_color(percent: float) -> str:
    if percent >= 90.0:
        return "green"
    if percent >= 60.0:
        return "orange"
    return "red"


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "coverage.json")
    if not path.is_file():
        print(f"{path} not found; run `make coverage` first.")
        return 1
    data = json.loads(path.read_text(encoding="utf-8"))
    groups: dict[str, dict[str, int]] = defaultdict(lambda: {"statements": 0, "missing": 0})
    for name, info in data.get("files", {}).items():
        parts = Path(name).parts
        package = parts[1] if len(parts) > 1 and parts[0] == "src" else parts[0]
        summary = info.get("summary", {})
        groups[package]["statements"] += int(summary.get("num_statements", 0))
        groups[package]["missing"] += int(summary.get("missing_lines", 0))
    width = max((len(name) for name in groups), default=7)
    print(f"\n{'package':<{width}}  statements  missing  statements %")
    print("-" * (width + 32))
    for name in sorted(groups):
        statements = groups[name]["statements"]
        missing = groups[name]["missing"]
        percent = (100.0 * (statements - missing) / statements) if statements else 100.0
        missing_cell = _tint(f"{missing:>7}", "red" if missing else "green")
        percent_cell = _tint(f"{percent:6.1f}%", _percent_color(percent))
        print(f"{name:<{width}}  {statements:>9}  {missing_cell}  {percent_cell}")
    totals = data.get("totals", {})
    print("-" * (width + 32))
    total_percent = float(totals.get("percent_statements_covered", 0.0))
    total_missing = int(totals.get("missing_lines", 0))
    total_missing_cell = _tint(f"{total_missing:>7}", "red" if total_missing else "green")
    print(
        f"{'TOTAL':<{width}}  {int(totals.get('num_statements', 0)):>9}  "
        f"{total_missing_cell}  {_tint(f'{total_percent:6.1f}%', _percent_color(total_percent))}"
    )
    branch_total = float(totals.get("percent_covered", 0.0))
    print(f"Branch-aware total: {_tint(f'{branch_total:.1f}%', _percent_color(branch_total))}")
    print("HTML report: htmlcov/index.html (each package folder lists its module files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
