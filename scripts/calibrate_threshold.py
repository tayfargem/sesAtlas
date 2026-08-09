import argparse
import csv
import json
from pathlib import Path

from speaker_recognition.benchmark.metrics import equal_error_rate, verification_rates
from speaker_recognition.config import load_config
from speaker_recognition.pipeline import create_services
from speaker_recognition.utils.normalization import normalize_l2


def main() -> None:
    parser = argparse.ArgumentParser(description="Calibrate same/different speaker thresholds")
    parser.add_argument("manifest", help="CSV: left_path,right_path,is_same")
    parser.add_argument("--config", default="config/application.yaml")
    parser.add_argument("--target-far", type=float, default=0.01)
    parser.add_argument("--output", default="reports/calibration.json")
    args = parser.parse_args()
    runtime = create_services(load_config(args.config))
    same: list[float] = []
    different: list[float] = []
    try:
        with Path(args.manifest).open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                left = runtime.pipeline.embed_file(row["left_path"])
                right = runtime.pipeline.embed_file(row["right_path"])
                score = float(normalize_l2(left) @ normalize_l2(right))
                (same if row["is_same"].lower() == "true" else different).append(score)
    finally:
        runtime.close()
    eer, eer_threshold = equal_error_rate(same, different)
    candidates = sorted(set(same + different))
    target_threshold = 1.0
    for threshold in candidates:
        far, _ = verification_rates(same, different, threshold)
        if far <= args.target_far:
            target_threshold = threshold
            break
    far, frr = verification_rates(same, different, target_threshold)
    report = {
        "sameSpeaker": {"count": len(same), "scores": same},
        "differentSpeaker": {"count": len(different), "scores": different},
        "eer": eer,
        "eerThreshold": eer_threshold,
        "targetFar": args.target_far,
        "targetFarThreshold": target_threshold,
        "farAtTarget": far,
        "frrAtTarget": frr,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
