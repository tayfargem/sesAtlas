#!/usr/bin/env python3
"""Color the coverage.py HTML report: green = covered, red = missed, yellow/orange = partial.

coverage.py rewrites ``htmlcov/`` on every run, so the generated stylesheet and
index tables are themed in place after each report instead of editing the
upstream template.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

#: Exact background hex codes in coverage's default light theme, mapped to the
#: SesAtlas palette. Dark-mode variants (inside prefers-color-scheme blocks)
#: are left untouched.
_STYLE_SWAPS = {
    "#eeffee": "#a9f0a2",  # covered lines -> green
    "#ffeeee": "#ffb0b0",  # missed lines -> red
    "#ffffd5": "#ffcf80",  # partial branches -> orange
    "#dfd": "#8be08b",  # legend swatch: covered
    "#fdd": "#ff9e9e",  # legend swatch: missed
    "#ffa": "#ffa94d",  # legend swatch: partial
}

#: Injected into every HTML page; colors the percentage cells the index tables
#: emit as ``<td data-ratio="covered total">XX.X%</td>``.
_CELL_STYLE = """
/* sesatlas-theme-start */
td[data-ratio].cov-high { background: #c6f3c6; }
td[data-ratio].cov-mid { background: #ffe3a3; }
td[data-ratio].cov-low { background: #ffc2c2; }
/* sesatlas-theme-end */
"""

_RATIO_CELL = re.compile(r'<td data-ratio="\d+ \d+">([\d.]+)%</td>')


def _cell_class(percent: float) -> str:
    if percent >= 90.0:
        return "cov-high"
    if percent >= 60.0:
        return "cov-mid"
    return "cov-low"


def _theme_cell(match: re.Match[str]) -> str:
    return match.group(0).replace("<td ", f'<td class="{_cell_class(float(match.group(1)))}" ', 1)


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "htmlcov")
    if not root.is_dir():
        print(f"{root} not found; run `make coverage` first.")
        return 1
    for css in root.glob("style_*.css"):
        text = css.read_text(encoding="utf-8")
        for old, new in _STYLE_SWAPS.items():
            text = text.replace(old, new)
        css.write_text(text, encoding="utf-8")
    pages = 0
    for page in root.glob("*.html"):
        text = page.read_text(encoding="utf-8")
        if "sesatlas-theme-start" not in text:
            text = text.replace("</head>", f"<style>{_CELL_STYLE}</style></head>", 1)
        text, count = _RATIO_CELL.subn(_theme_cell, text)
        page.write_text(text, encoding="utf-8")
        pages += 1 if count or "sesatlas-theme-start" in text else 0
    stylesheets = len(list(root.glob("style_*.css")))
    print(f"Themed {stylesheets} stylesheet(s) and the HTML pages in {root}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
