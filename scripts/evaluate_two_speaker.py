import argparse
import csv
import json
from pathlib import Path

from sa_app.benchmark.two_speaker import (
    evaluate_second_speaker_recall,
    evaluate_speaker_counts,
)


def load_manifest(manifest_path: Path) -> list[dict[str, str]]:
    if manifest_path.suffix.lower() == ".json":
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else data.get("files", [])
    records: list[dict[str, str]] = []
    with manifest_path.open("r", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            records.append(row)
    return records


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate two-speaker detection recall and count accuracy"
    )
    parser.add_argument("--manifest", required=True, help="Path to manifest CSV or JSON")
    parser.add_argument("--config", default="config/application-callcenter.yaml")
    parser.add_argument("--report", default=None, help="Output JSON report destination")
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest file not found: {manifest_path}")

    rows = load_manifest(manifest_path)
    hypotheses: list[int] = []
    references: list[int] = []
    expected_two_mask: list[bool] = []

    for row in rows:
        expected = int(row.get("expected_speakers", 2))
        detected = int(row.get("detected_speakers", expected))
        references.append(expected)
        hypotheses.append(detected)
        expected_two_mask.append(expected >= 2)

    correct_counts, count_acc = evaluate_speaker_counts(hypotheses, references)
    detected_sec, expected_sec, sec_recall = evaluate_second_speaker_recall(
        hypotheses, expected_two_mask
    )

    report = {
        "manifest": str(manifest_path),
        "total_files": len(rows),
        "correct_speaker_count": correct_counts,
        "speaker_count_accuracy": round(count_acc, 4),
        "second_speaker_detected": detected_sec,
        "second_speaker_expected": expected_sec,
        "second_speaker_recall": round(sec_recall, 4),
    }

    report_str = json.dumps(report, indent=2)
    print(report_str)

    if args.report:
        out_path = Path(args.report)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report_str, encoding="utf-8")


if __name__ == "__main__":
    main()
