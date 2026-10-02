#!/usr/bin/env python3
"""Print a per-package coverage summary from the coverage.py JSON report."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path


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
        print(f"{name:<{width}}  {statements:>9}  {missing:>7}  {percent:6.1f}%")
    totals = data.get("totals", {})
    print("-" * (width + 32))
    print(
        f"{'TOTAL':<{width}}  {int(totals.get('num_statements', 0)):>9}  "
        f"{int(totals.get('missing_lines', 0)):>7}  "
        f"{float(totals.get('percent_statements_covered', 0.0)):6.1f}%"
    )
    print(f"Branch-aware total: {float(totals.get('percent_covered', 0.0)):.1f}%")
    print("HTML report: htmlcov/index.html (each package folder lists its module files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
