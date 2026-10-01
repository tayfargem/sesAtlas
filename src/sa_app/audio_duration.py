"""Per-file audio duration, probed from the container header on demand.

``soundfile.info`` reads a file's header rather than decoding it, so a duration is
cheap next to an analysis run. It is still one open and parse per file, and the
record lists here can span a whole source, so the probe is shared and memoised for
the life of a request: a page that walks the same tree twice (the source-analysis
scan and its subfolder list, for instance) pays for each file once.

Nothing is persisted. The data-source registry keeps an aggregate
``totalDurationSeconds`` that goes stale until a source is explicitly refreshed;
these values are always current for the request that asked for them.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import soundfile as sf


class DurationProbe:
    """Header-probe audio durations, remembering each path for one request."""

    def __init__(self) -> None:
        self._cache: dict[Path, float | None] = {}

    def duration(self, path: Path | str) -> float | None:
        """Seconds of audio in ``path``, or ``None`` when it cannot be read.

        ``None`` means "unknown", not "zero": an unreadable or truncated file must
        not be presented as a recording of no length.
        """
        key = Path(path)
        if key not in self._cache:
            try:
                self._cache[key] = max(0.0, float(sf.info(key).duration))
            except (RuntimeError, OSError, ValueError):
                self._cache[key] = None
        return self._cache[key]

    def total(self, paths: Iterable[Path | str]) -> tuple[float, int]:
        """Sum the readable durations in ``paths``, and count the unreadable ones.

        The unreadable count is returned so a list can say "12 files, 3 unreadable"
        instead of quietly reporting a total that is short by three recordings.
        """
        total = 0.0
        unreadable = 0
        for path in paths:
            value = self.duration(path)
            if value is None:
                unreadable += 1
            else:
                total += value
        return total, unreadable

    def durations(self, paths: Iterable[Path | str]) -> dict[Path, float | None]:
        """Probe each path, sharing one pass for callers that need them all."""
        return {Path(path): self.duration(path) for path in paths}
