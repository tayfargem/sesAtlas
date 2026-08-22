import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np

from speaker_recognition.config.models import ApplicationConfig
from speaker_recognition.emotion import EmotionAnalysisService
from speaker_recognition.emotion.service import SENTIMENT_GROUPS


def _sentiment(label: str) -> str:
    for sentiment, labels in SENTIMENT_GROUPS.items():
        if label in labels:
            return sentiment
    return "uncertain"


def _classification(rows: list[dict[str, Any]], expected_key: str, predicted_key: str) -> dict:
    labels = sorted({str(row[expected_key]) for row in rows})
    confusion: dict[str, Counter[str]] = {label: Counter() for label in labels}
    for row in rows:
        confusion[str(row[expected_key])][str(row[predicted_key])] += 1
    per_class = {}
    for label in labels:
        tp = confusion[label][label]
        support = sum(confusion[label].values())
        predicted = sum(counts[label] for counts in confusion.values())
        precision = tp / predicted if predicted else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[label] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": support,
        }
    correct = sum(row[expected_key] == row[predicted_key] for row in rows)
    return {
        "accuracy": correct / len(rows) if rows else 0.0,
        "balancedAccuracy": float(np.mean([item["recall"] for item in per_class.values()]))
        if per_class
        else 0.0,
        "macroF1": float(np.mean([item["f1"] for item in per_class.values()]))
        if per_class
        else 0.0,
        "perClass": per_class,
        "confusionMatrix": {label: dict(confusion[label]) for label in labels},
    }


def run_emotion_benchmark(
    service: EmotionAnalysisService,
    config: ApplicationConfig,
    manifest: Path,
) -> dict[str, Any]:
    manifest = manifest.resolve()
    with manifest.open(encoding="utf-8", newline="") as handle:
        source_rows = list(csv.DictReader(handle))
    required = {"path", "label", "speaker_id", "condition"}
    if not source_rows or not required.issubset(source_rows[0]):
        raise ValueError("SER manifest must contain path,label,speaker_id,condition columns")
    started = perf_counter()
    try:
        import psutil

        process = psutil.Process()
        starting_rss = process.memory_info().rss
    except ImportError:
        process = None
        starting_rss = 0
    peak_rss = starting_rss
    rows: list[dict[str, Any]] = []
    errors = []
    for item in source_rows:
        path = Path(item["path"])
        if not path.is_absolute():
            path = manifest.parent / path
        item_started = perf_counter()
        try:
            result = service.analyze_audio(path)
            summaries = [track.summary for track in result.tracks if track.summary is not None]
            if not summaries:
                raise ValueError("No analyzable speech window")
            summary = summaries[0]
            latency_ms = (perf_counter() - item_started) * 1000
            rows.append(
                {
                    "path": str(path),
                    "speakerId": item["speaker_id"],
                    "condition": item["condition"],
                    "expected": item["label"],
                    "predicted": summary.dominant_emotion,
                    "expectedSentiment": _sentiment(item["label"]),
                    "predictedSentiment": summary.dominant_sentiment,
                    "latencyMs": latency_ms,
                    "audioSeconds": max(
                        (window.end_seconds for track in result.tracks for window in track.windows),
                        default=0.0,
                    ),
                }
            )
            if process is not None:
                peak_rss = max(peak_rss, process.memory_info().rss)
        except Exception as exc:
            errors.append({"path": str(path), "error": type(exc).__name__, "detail": str(exc)})
    latencies = np.asarray([row["latencyMs"] for row in rows], dtype=np.float64)
    audio_seconds = sum(row["audioSeconds"] for row in rows)
    elapsed = perf_counter() - started
    by_condition = {}
    for condition, condition_rows in sorted(
        (key, list(value))
        for key, value in _group_by(rows, "condition").items()
    ):
        by_condition[condition] = _classification(condition_rows, "expected", "predicted")
    clean_accuracy = by_condition.get("clean", {}).get("accuracy")
    for metrics in by_condition.values():
        metrics["accuracyDeltaFromClean"] = (
            metrics["accuracy"] - clean_accuracy if clean_accuracy is not None else None
        )
    model_revision = None
    model_manifest = Path(config.paths.models) / "model-manifest.json"
    if model_manifest.is_file():
        manifest_data = json.loads(model_manifest.read_text(encoding="utf-8"))
        model_revision = manifest_data.get(config.emotion.model, {}).get("revision")
    return {
        "kind": "speech-emotion-recognition",
        "model": service.model_key,
        "modelRevision": model_revision,
        "manifest": str(manifest),
        "manifestSha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "rows": len(rows),
        "errors": errors,
        "classification": _classification(rows, "expected", "predicted"),
        "sentiment": _classification(rows, "expectedSentiment", "predictedSentiment"),
        "conditions": by_condition,
        "latency": {
            "p50Ms": float(np.percentile(latencies, 50)) if latencies.size else None,
            "p95Ms": float(np.percentile(latencies, 95)) if latencies.size else None,
            "rtf": elapsed / audio_seconds if audio_seconds else None,
        },
        "memory": {
            "startingRssMb": starting_rss / (1024 * 1024) if process is not None else None,
            "peakRssMb": peak_rss / (1024 * 1024) if process is not None else None,
            "deltaRssMb": (peak_rss - starting_rss) / (1024 * 1024)
            if process is not None
            else None,
        },
        "effectiveEmotionConfig": config.emotion.model_dump(mode="json"),
        "predictions": rows,
    }


def _group_by(rows: list[dict[str, Any]], key: str) -> dict[str, list[dict[str, Any]]]:
    output: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        output[str(row[key])].append(row)
    return output
