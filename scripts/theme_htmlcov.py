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

#: Injected into every HTML page; colors each index row (module/function) by
#: its Total coverage, so the result reads top-to-bottom instead of per cell.
_ROW_STYLE = """
/* sesatlas-theme-start */
tr.cov-row-high td { background: #c6f3c6; }
tr.cov-row-mid td { background: #ffe3a3; }
tr.cov-row-low td { background: #ffc2c2; }
/* sesatlas-theme-end */
"""

_PERCENT_CELL = re.compile(r'<td [^>]*data-ratio="\d+ \d+">([\d.]+)%</td>')
_TR_REGION = re.compile(r'<tr class="(region|total)">(.*?)</tr>', re.DOTALL)
_OLD_CELL_CLASS = re.compile(r' class="cov-(high|mid|low)"(?=[^>]*data-ratio)')


def _row_class(percent: float) -> str:
    if percent >= 90.0:
        return "cov-row-high"
    if percent >= 60.0:
        return "cov-row-mid"
    return "cov-row-low"


def _theme_row(match: re.Match[str]) -> str:
    kind, body = match.group(1), match.group(2)
    percents = _PERCENT_CELL.findall(body)
    if not percents:
        return match.group(0)
    # The last ratio cell is the row's Total coverage column.
    return f'<tr class="{kind} {_row_class(float(percents[-1]))}">{body}</tr>'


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
    for page in root.glob("*.html"):
        text = page.read_text(encoding="utf-8")
        # Drop the previous pass' injected style block and per-cell classes so
        # reruns stay idempotent.
        text = re.sub(
            r"<style>\n/\* sesatlas-theme-start \*/.*?/\* sesatlas-theme-end \*/\n</style>",
            "",
            text,
            flags=re.DOTALL,
        )
        text = _OLD_CELL_CLASS.sub("", text)
        text = _TR_REGION.sub(_theme_row, text)
        text = text.replace("</head>", f"<style>{_ROW_STYLE}</style></head>", 1)
        page.write_text(text, encoding="utf-8")
    stylesheets = len(list(root.glob("style_*.css")))
    print(f"Themed {stylesheets} stylesheet(s) and the HTML pages in {root}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
