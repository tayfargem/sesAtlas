"""Bootstrap a local SesAtlas installation, including its selected model snapshots."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_DOWNLOADER = PROJECT_ROOT / "scripts" / "download_models.py"

MODEL_GROUPS: dict[str, tuple[str, ...]] = {
    # Default local speaker-recognition and SER models.
    "default": ("campplus", "emotion2vec_plus_base"),
    # Both supported SER profiles.
    "ser": ("emotion2vec_plus_base", "emotion2vec_plus_large"),
    # Every supported offline model artifact.
    "all": ("all",),
    "none": (),
}
MODEL_NAMES = {
    "redimnet2",
    "campplus",
    "ecapa",
    "diarization",
    "emotion2vec_plus_base",
    "emotion2vec_plus_large",
}


def resolve_models(value: str) -> tuple[str, ...]:
    """Resolve a named model group or a comma-separated provider list."""
    normalized = value.strip().lower()
    if normalized in MODEL_GROUPS:
        return MODEL_GROUPS[normalized]

    selected = tuple(item.strip() for item in normalized.split(",") if item.strip())
    invalid = sorted(set(selected) - MODEL_NAMES)
    if not selected or invalid:
        choices = ", ".join(sorted((*MODEL_GROUPS, *MODEL_NAMES)))
        invalid_text = ", ".join(invalid) if invalid else value
        raise ValueError(f"Unknown model selection '{invalid_text}'. Valid values: {choices}")
    return tuple(dict.fromkeys(selected))


def run(command: Sequence[str]) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Install SesAtlas dependencies and download the immutable model snapshots needed "
            "by the selected profile."
        )
    )
    parser.add_argument(
        "--models",
        default="default",
        help=(
            "Model group or comma-separated providers (default: default = CAM++ and "
            "Emotion2Vec+ Base; also: ser, all, none)"
        ),
    )
    parser.add_argument("--models-dir", default="models")
    parser.add_argument(
        "--without-dev",
        action="store_true",
        help="Install runtime dependencies without test/lint/type-check tools",
    )
    parser.add_argument(
        "--skip-dependencies",
        action="store_true",
        help="Only prepare model snapshots",
    )
    parser.add_argument(
        "--skip-hooks",
        action="store_true",
        help="Do not configure the repository's Git hooks",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        models = resolve_models(args.models)
    except ValueError as exc:
        parser.error(str(exc))

    if not args.skip_hooks and (PROJECT_ROOT / ".git").exists():
        if shutil.which("git") is None:
            print("Git was not found; repository hooks were not configured.")
        else:
            run(("git", "config", "core.hooksPath", ".githooks"))

    if not args.skip_dependencies:
        extras = "full" if args.without_dev else "full,dev"
        run(
            (
                sys.executable,
                "-m",
                "pip",
                "install",
                "-c",
                "constraints/compatible.txt",
                "-e",
                f".[{extras}]",
            )
        )

    for model in models:
        run(
            (
                sys.executable,
                str(MODEL_DOWNLOADER.relative_to(PROJECT_ROOT)),
                model,
                "--models-dir",
                args.models_dir,
            )
        )

    if models:
        print(f"SesAtlas is installed; verified models are available under {args.models_dir}.")
    else:
        print("SesAtlas dependencies are installed; model download was skipped.")


if __name__ == "__main__":
    main()
