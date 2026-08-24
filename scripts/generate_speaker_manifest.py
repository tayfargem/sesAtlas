"""Generate sesAtlas-compatible speaker manifests from a folder-based dataset.

Folder layouts like VoxForge group recordings as ``<speaker>-<date>-<code>/wav/*.wav``.
The real identity is only the first segment, so importing such a folder directly
would create one "speaker" per session folder. This script flattens sessions into
unique speakers using a regex pattern applied to the first-level folder name.

Outputs (into --output-dir):
- ``<name>.csv``             benchmark manifest: path,speaker_id,is_known
- ``<name>-enrollment.csv``  bulk enrollment manifest: speaker_id,path,display_name
- ``<name>-recordings.csv``  management-only: path,speaker_id,text (from prompts-original)

The recordings CSV is for data management only; sesAtlas never consumes it.
"""

import argparse
import csv
import re
import sys
from pathlib import Path

from speaker_recognition.data_sources import collect_speakers

DEFAULT_PATTERN = r"^([^-]+)-\d{8}-[^-]+$"


def load_prompt_texts(session_directory: Path) -> dict[str, str]:
    """Map lowercase wav stem -> prompt text from etc/prompts-original."""
    texts: dict[str, str] = {}
    prompts = session_directory / "etc" / "prompts-original"
    if not prompts.is_file():
        return texts
    for line in prompts.read_text(encoding="utf-8", errors="replace").splitlines():
        key, separator, text = line.partition(" ")
        if separator and key.strip():
            texts[key.strip().lower()] = text.strip()
    return texts


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default="data/voxforge_a48", type=Path)
    parser.add_argument("--pattern", default=DEFAULT_PATTERN)
    parser.add_argument("--name", default=None, help="Output base name (default: root name)")
    parser.add_argument("--output-dir", default="data/manifests", type=Path)
    parser.add_argument("--skip-recordings", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    root = args.root.resolve()
    if not root.is_dir():
        print(f"Root does not exist: {root}", file=sys.stderr)
        return 1
    try:
        pattern = re.compile(args.pattern)
    except re.error as exc:
        print(f"Invalid pattern: {exc}", file=sys.stderr)
        return 1

    name = args.name or root.name
    groups, ignored = collect_speakers(root, pattern)
    if not groups:
        print("No speaker matched the pattern; nothing to write.", file=sys.stderr)
        return 1

    print(f"Unique speakers : {len(groups)}")
    print(f"Ignored folders : {len(ignored)}")
    for folder in ignored:
        print(f"  - {folder}")
    widest = max(groups.items(), key=lambda item: len(item[1]))
    print(f"Most recordings : {widest[0]} ({len(widest[1])} files)")

    benchmark_rows: list[list[str]] = []
    enrollment_rows: list[list[str]] = []
    recording_rows: list[list[str]] = []
    prompt_cache: dict[Path, dict[str, str]] = {}
    for speaker_id, files in sorted(groups.items()):
        for audio in files:
            benchmark_rows.append([str(audio), speaker_id, "true"])
            enrollment_rows.append([speaker_id, str(audio), speaker_id])
            if not args.skip_recordings:
                # prompts live in <session>/etc; find the session dir of this file
                session_dir = next(
                    (ancestor for ancestor in audio.parents if (ancestor / "etc").is_dir()),
                    None,
                )
                if session_dir is not None:
                    if session_dir not in prompt_cache:
                        prompt_cache[session_dir] = load_prompt_texts(session_dir)
                    text = prompt_cache[session_dir].get(audio.stem.lower(), "")
                else:
                    text = ""
                recording_rows.append([str(audio), speaker_id, text])

    outputs = [
        (args.output_dir / f"{name}.csv", ["path", "speaker_id", "is_known"], benchmark_rows),
        (
            args.output_dir / f"{name}-enrollment.csv",
            ["speaker_id", "path", "display_name"],
            enrollment_rows,
        ),
    ]
    if not args.skip_recordings:
        outputs.append(
            (
                args.output_dir / f"{name}-recordings.csv",
                ["path", "speaker_id", "text"],
                recording_rows,
            )
        )

    if not args.dry_run:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for path, header, rows in outputs:
            write_csv(path, header, rows)

    print(f"{'DRY RUN - ' if args.dry_run else ''}Written files:")
    for path, _, rows in outputs:
        print(f"  {path} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
