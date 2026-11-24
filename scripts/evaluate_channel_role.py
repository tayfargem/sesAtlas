"""Evaluate IVR-based stereo channel role detection on a labelled manifest.

Usage:
    python scripts/evaluate_channel_role.py \\
        --manifest data/manifests/channel-role.csv \\
        --config config/application-callcenter.yaml \\
        --references-dir data/ivr-references \\
        --report reports/channel-role.json
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from sa_app.benchmark.channel_role import (
    ChannelRoleTrial,
    evaluate_channel_role,
    render_channel_role_markdown,
    sweep_channel_role_thresholds,
)
from sa_app.config import load_config
from sa_core.audio import load_audio
from sa_core.vad import create_vad
from sa_speaker.channel_role import (
    detect_our_channel,
    load_reference_embeddings_from_dir,
    load_reference_embeddings_from_repository,
)
from sa_speaker.embedding import create_embedder
from sa_speaker.persistence import SpeakerRepository

_CHANNEL_MAP: dict[str, int] = {
    "0": 0,
    "left": 0,
    "l": 0,
    "1": 1,
    "right": 1,
    "r": 1,
}


def load_manifest(manifest_path: Path, *, split: str | None = None) -> list[dict[str, str]]:
    """Read a CSV or JSON channel-role manifest, optionally filtering by ``split``."""
    if manifest_path.suffix.lower() == ".json":
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        rows: list[dict[str, str]] = data if isinstance(data, list) else data.get("files", [])
    else:
        with manifest_path.open("r", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))

    if split is not None:
        target = split.strip().lower()
        rows = [row for row in rows if row.get("split", "").strip().lower() == target]
    return rows


def parse_expected_channel(raw: str | None) -> tuple[int | None, bool]:
    """Parse ``our_channel`` manifest cell into ``(channel_index, is_unusable)``."""
    token = (raw or "").strip().lower()
    if token in {"", "unusable", "unknown", "na", "n/a"}:
        return None, True
    if token not in _CHANNEL_MAP:
        raise ValueError(
            f"Unsupported our_channel label {raw!r}; expected 0/1/left/right or unusable"
        )
    return _CHANNEL_MAP[token], False


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate IVR-based stereo channel role detection against coin-flip baselines"
    )
    parser.add_argument("--manifest", required=True, help="Path to CSV or JSON manifest")
    parser.add_argument(
        "--config",
        default="config/application-callcenter.yaml",
        help="YAML configuration profile",
    )
    parser.add_argument(
        "--references-dir",
        default=None,
        help="Optional directory of IVR voice clips (overrides catalog ROBOT lookup)",
    )
    parser.add_argument(
        "--split",
        default=None,
        help="Optional manifest split filter (e.g. calib or test)",
    )
    parser.add_argument(
        "--sweep",
        action="store_true",
        help="Include a (min_score, min_margin) threshold calibration grid in the report",
    )
    parser.add_argument("--report", default=None, help="Output JSON report destination")
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest file not found: {manifest_path}")

    config = load_config(args.config)
    embedder = create_embedder(config.embedding)
    vad = create_vad(config.vad) if config.vad.enabled else None

    references_dir = (
        Path(args.references_dir) if args.references_dir else config.channel_role.references_dir
    )
    if references_dir is not None:
        references = load_reference_embeddings_from_dir(
            references_dir,
            embedder,
            target_sample_rate=config.audio.target_sample_rate,
            vad=vad,
            window_seconds=config.channel_role.window_seconds,
            window_hop_seconds=config.channel_role.window_hop_seconds,
            min_speech_seconds=config.channel_role.min_speech_seconds,
        )
        reference_source = str(references_dir)
    else:
        repository = SpeakerRepository(config.paths.database)
        try:
            references = load_reference_embeddings_from_repository(
                repository,
                embedder.model_key,
                speaker_id=config.channel_role.reference_speaker_id,
            )
        finally:
            repository.close()
        reference_source = f"catalog:{config.channel_role.reference_speaker_id}"

    rows = load_manifest(manifest_path, split=args.split)
    trials: list[ChannelRoleTrial] = []
    transfer_groups: dict[str, list[ChannelRoleTrial]] = {}
    scored_calls: list[tuple[int | None, tuple[float | None, float | None], bool]] = []
    details: list[dict[str, Any]] = []

    for row in rows:
        audio_path = Path(row["path"])
        expected, unusable = parse_expected_channel(row.get("our_channel"))
        transfer_flag = (row.get("has_transfer") or "").strip().lower()
        if unusable:
            trial = ChannelRoleTrial(None, None, reason="UNUSABLE", unusable=True)
            trials.append(trial)
            scored_calls.append((None, (None, None), True))
            if transfer_flag in {"true", "false"}:
                transfer_groups.setdefault(transfer_flag, []).append(trial)
            details.append({"path": str(audio_path), "expected": None, "status": "unusable"})
            continue

        audio = load_audio(audio_path)
        result = detect_our_channel(
            audio,
            references,
            embedder,
            config.channel_role,
            vad=vad,
            target_sample_rate=config.audio.target_sample_rate,
        )
        trial = ChannelRoleTrial(
            expected_channel=expected,
            predicted_channel=result.our_channel,
            reason=result.reason,
        )
        trials.append(trial)
        scores_pair = (
            result.scores[0] if len(result.scores) > 0 else None,
            result.scores[1] if len(result.scores) > 1 else None,
        )
        scored_calls.append((expected, scores_pair, False))
        if transfer_flag in {"true", "false"}:
            transfer_groups.setdefault(transfer_flag, []).append(trial)
        details.append(
            {
                "path": str(audio_path),
                "expected": expected,
                "predicted": result.our_channel,
                "decision": result.decision,
                "reason": result.reason,
                "scores": list(result.scores),
                "margin": result.margin,
                "has_transfer": transfer_flag or None,
                "matched_window_seconds": (
                    list(result.matched_window_seconds)
                    if result.matched_window_seconds is not None
                    else None
                ),
            }
        )

    metrics = evaluate_channel_role(trials)
    report: dict[str, Any] = {
        "manifest": str(manifest_path),
        "split": args.split,
        "config": args.config,
        "embedding_model": embedder.model_key,
        "reference_source": reference_source,
        "reference_count": len(references),
        **metrics,
    }
    if transfer_groups:
        report["by_transfer"] = {
            key: evaluate_channel_role(group_trials)
            for key, group_trials in sorted(transfer_groups.items())
        }
    if args.sweep:
        report["threshold_sweep"] = sweep_channel_role_thresholds(scored_calls)
    report["files"] = details

    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(render_channel_role_markdown(metrics))
    print()
    print(json.dumps({k: v for k, v in report.items() if k != "files"}, indent=2))


if __name__ == "__main__":
    main()
