import argparse
import csv
import json
from pathlib import Path

from speaker_recognition.benchmark.metrics import equal_error_rate, verification_rates
from speaker_recognition.calibration import calibration_fingerprint, calibration_scope
from speaker_recognition.config import load_config
from speaker_recognition.matching import metric_scores
from speaker_recognition.pipeline import create_services

METRICS = ("cosine", "l2", "hamming", "hybrid")


def _target_threshold(same: list[float], different: list[float], target_far: float) -> float:
    candidates = sorted(set(same + different))
    threshold = 1.0
    for candidate in candidates:
        far, _ = verification_rates(same, different, candidate)
        if far <= target_far:
            threshold = candidate
            break
    return threshold


def main() -> None:
    parser = argparse.ArgumentParser(description="Calibrate hybrid speaker matching thresholds")
    parser.add_argument("manifest", help="CSV: left_path,right_path,is_same")
    parser.add_argument("--config", default="config/base.yaml")
    parser.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=None,
        help="Override config key=value (dot notation)",
    )
    parser.add_argument("--target-far", type=float, default=0.01)
    parser.add_argument("--output")
    args, unknown = parser.parse_known_args()
    overrides: list[str] = list(getattr(args, "overrides", None) or [])
    index = 0
    while index < len(unknown):
        token = unknown[index]
        if token.startswith("--") and "." in token:
            if "=" in token:
                key, value = token[2:].split("=", 1)
                overrides.append(f"{key}={value}")
                index += 1
            else:
                if index + 1 >= len(unknown) or unknown[index + 1].startswith("--"):
                    raise SystemExit(f"Override {token} requires a value")
                overrides.append(f"{token[2:]}={unknown[index+1]}")
                index += 2
        else:
            parser.error(f"unrecognized arguments: {' '.join(unknown[index:])}")
    config = load_config(args.config, overrides if overrides else None)
    runtime = create_services(config)
    distributions = {
        metric: {"same": [], "different": []} for metric in METRICS
    }
    try:
        with Path(args.manifest).open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                left = runtime.pipeline.embed_file(row["left_path"])
                right = runtime.pipeline.embed_file(row["right_path"])
                bucket = "same" if row["is_same"].lower() == "true" else "different"
                for metric in METRICS:
                    scores, _ = metric_scores(
                        left.reshape(1, -1),
                        right.reshape(1, -1),
                        metric,
                        config.search,
                    )
                    distributions[metric][bucket].append(float(scores[0, 0]))
    finally:
        runtime.close()

    metric_reports = {}
    for metric, values in distributions.items():
        same = values["same"]
        different = values["different"]
        eer, eer_threshold = equal_error_rate(same, different)
        target_threshold = _target_threshold(same, different, args.target_far)
        far, frr = verification_rates(same, different, target_threshold)
        metric_reports[metric] = {
            "sameSpeaker": {"count": len(same), "scores": same},
            "differentSpeaker": {"count": len(different), "scores": different},
            "eer": eer,
            "eerThreshold": eer_threshold,
            "targetFar": args.target_far,
            "targetFarThreshold": target_threshold,
            "farAtTarget": far,
            "frrAtTarget": frr,
            "minTop1Top2Margin": config.identification.profile_for(
                metric
            ).min_top1_top2_margin,
        }
    report = {
        "fingerprint": calibration_fingerprint(config, runtime.embedder.model_key),
        "scope": calibration_scope(config, runtime.embedder.model_key),
        "metrics": metric_reports,
    }
    output = Path(args.output) if args.output else config.paths.calibration
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
