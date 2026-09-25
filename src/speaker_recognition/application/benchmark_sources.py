"""Application helpers for materializing registered benchmark sources."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any


def write_benchmark_manifest(
    destination: Path,
    source_path: Path,
    inventory: list[dict[str, Any]],
) -> Path:
    """Write a benchmark CSV for a registered folder and return its path."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["path", "speaker_id", "is_known"])
        for speaker in inventory:
            if speaker["speakerId"] == "unassigned":
                continue
            for relative_path in speaker["files"]:
                writer.writerow(
                    [str(source_path / relative_path), speaker["speakerId"], "true"]
                )
    return destination
