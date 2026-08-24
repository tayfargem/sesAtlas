import csv
import itertools
from collections.abc import Callable
from pathlib import Path
from time import perf_counter

from speaker_recognition.exceptions import InvalidAudioError, NoSpeechDetectedError
from speaker_recognition.pipeline.factory import ApplicationServices

from .metrics import latency_percentiles
from .store import save_benchmark_run

FAILED_FILES_LIMIT = 50

ProgressCallback = Callable[[int, int, str], None]


def _catalog_snapshot(runtime: ApplicationServices, rows: list[dict]) -> dict:
    expected = sorted(
        {
            str(row.get("speaker_id") or row.get("expected_speaker"))
            for row in rows
            if row.get("is_known", "true").lower() == "true"
        }
    )
    enrolled = sorted(
        profile.speaker_id
        for profile in runtime.repository.list_profiles(runtime.embedder.model_key)
    )
    enrolled_set = set(enrolled)
    missing = [speaker for speaker in expected if speaker not in enrolled_set]
    return {
        "modelKey": runtime.embedder.model_key,
        "enrolledSpeakers": enrolled,
        "coverage": {
            "expectedCount": len(expected),
            "enrolledOverlap": sum(1 for speaker in expected if speaker in enrolled_set),
            "missingFromCatalog": missing,
        },
    }


def _run_rows(
    runtime: ApplicationServices,
    rows: list[dict],
    progress_cb: ProgressCallback | None = None,
) -> dict:
    latencies: list[float] = []
    correct = known = unknown = rejected_unknown = false_identifications = processing_errors = 0
    audio_seconds = 0.0
    reason_counts: dict[str, int] = {}
    similarities: list[float] = []
    per_speaker: dict[str, dict[str, float]] = {}
    threshold_blocked_scores: list[float] = []
    confusions: dict[tuple[str, str], list[float]] = {}
    failed_files: list[dict[str, str]] = []
    wall_start = perf_counter()
    total_rows = len(rows)
    if progress_cb is not None:
        progress_cb(0, total_rows, "")
    for index, row in enumerate(rows, start=1):
        is_known = row.get("is_known", "true").lower() == "true"
        if is_known:
            known += 1
        else:
            unknown += 1
        start = perf_counter()
        try:
            result = runtime.pipeline.process(row["path"])
        except (InvalidAudioError, NoSpeechDetectedError) as exc:
            processing_errors += 1
            latencies.append((perf_counter() - start) * 1000)
            if len(failed_files) < FAILED_FILES_LIMIT:
                failed_files.append({"path": row["path"], "error": str(exc)})
            if progress_cb is not None:
                progress_cb(index, total_rows, row["path"])
            continue
        latencies.append((perf_counter() - start) * 1000)
        speaker = result.speakers[0] if result.speakers else None
        expected = None
        if is_known:
            expected = str(row.get("speaker_id") or row.get("expected_speaker") or "")
            if not expected:
                raise ValueError("Benchmark rows require speaker_id or expected_speaker")
            stats = per_speaker.setdefault(
                expected,
                {"attempts": 0, "correct": 0, "unknownReturned": 0, "similaritySum": 0.0},
            )
            stats["attempts"] += 1
            if speaker is None:
                reason_counts["NO_SPEAKER"] = reason_counts.get("NO_SPEAKER", 0) + 1
                continue
            if speaker.similarity is not None:
                similarities.append(float(speaker.similarity))
                stats["similaritySum"] += float(speaker.similarity)
            matched_reason = speaker.reason or (
                "MATCH" if speaker.decision == "MATCH" else "UNKNOWN"
            )
            reason_counts[matched_reason] = reason_counts.get(matched_reason, 0) + 1
            best = speaker.candidates[0] if speaker.candidates else None
            if speaker.decision == "UNKNOWN":
                stats["unknownReturned"] += 1
                if best is not None and best.speaker_id == expected:
                    threshold_blocked_scores.append(float(best.score))
            elif speaker.identity == expected:
                correct += 1
                stats["correct"] += 1
            elif best is not None:
                pair = (expected, best.speaker_id)
                confusions.setdefault(pair, []).append(float(best.score))
        else:
            if speaker and speaker.decision == "UNKNOWN":
                rejected_unknown += 1
            elif speaker:
                false_identifications += 1
        audio_seconds += sum(item.speech_duration_seconds for item in result.speakers)
        if progress_cb is not None:
            progress_cb(index, total_rows, row["path"])
    wall = perf_counter() - wall_start
    per_speaker_rows = [
        {
            "speakerId": speaker_id,
            "attempts": int(stats["attempts"]),
            "correct": int(stats["correct"]),
            "unknownReturned": int(stats["unknownReturned"]),
            "avgSimilarity": (
                float(stats["similaritySum"]) / int(stats["attempts"])
                if int(stats["attempts"])
                else None
            ),
        }
        for speaker_id, stats in sorted(per_speaker.items())
    ]
    report = {
        "model": runtime.embedder.model_key,
        "files": len(rows),
        "top1Accuracy": correct / known if known else 0.0,
        "knownRecall": correct / known if known else 0.0,
        "unknownRejectionRate": rejected_unknown / unknown if unknown else 0.0,
        "falseIdentificationRate": false_identifications / unknown if unknown else 0.0,
        "processingErrors": processing_errors,
        "processingErrorRate": processing_errors / len(rows) if rows else 0.0,
        "knownRows": known,
        "unknownRows": unknown,
        **latency_percentiles(latencies),
        "wallClockSeconds": wall,
        "rtf": wall / audio_seconds if audio_seconds else 0.0,
        "filesPerSecond": len(rows) / wall if wall else 0.0,
        "audioSecondsPerSecond": audio_seconds / wall if wall else 0.0,
        "decisionReasons": dict(sorted(reason_counts.items())),
        "similarityStats": {
            "min": min(similarities) if similarities else None,
            "mean": sum(similarities) / len(similarities) if similarities else None,
            "max": max(similarities) if similarities else None,
        },
        "perSpeaker": per_speaker_rows,
        "thresholdBlocked": {
            "count": len(threshold_blocked_scores),
            "avgBestScore": (
                sum(threshold_blocked_scores) / len(threshold_blocked_scores)
                if threshold_blocked_scores
                else None
            ),
        },
        "topConfusions": [
            {
                "expected": pair[0],
                "returned": pair[1],
                "count": len(scores),
                "avgSimilarity": sum(scores) / len(scores),
            }
            for pair, scores in sorted(confusions.items(), key=lambda kv: -len(kv[1]))[:20]
        ],
        "failedFiles": failed_files,
        "catalog": _catalog_snapshot(runtime, rows),
    }
    try:
        import psutil

        process = psutil.Process()
        report["residentMemoryBytes"] = process.memory_info().rss
        report["cpuPercent"] = process.cpu_percent(interval=None)
    except ImportError:
        pass
    return report


def run_benchmark(
    runtime: ApplicationServices,
    manifest: Path,
    file_count: int | None = None,
    *,
    record: bool = True,
    progress_cb: ProgressCallback | None = None,
) -> dict:
    with manifest.open("r", encoding="utf-8", newline="") as handle:
        source_rows = list(csv.DictReader(handle))
    if not source_rows:
        raise ValueError("Benchmark manifest is empty")
    for _ in range(runtime.config.benchmark.warmup_runs):
        runtime.pipeline.process(source_rows[0]["path"])
    if file_count is None:
        count = max(len(source_rows), runtime.config.benchmark.test_runs)
        rows = list(itertools.islice(itertools.cycle(source_rows), count))
    else:
        if file_count <= 0:
            raise ValueError("Benchmark file_count must be positive")
        rows = list(itertools.islice(itertools.cycle(source_rows), file_count))
    report = _run_rows(runtime, rows, progress_cb)
    if record:
        save_benchmark_run(report, runtime.config, manifest)
    return report


def run_scaling_benchmark(runtime: ApplicationServices, manifest: Path, scales: list[int]) -> dict:
    original_warmups = runtime.config.benchmark.warmup_runs
    # Warm up exactly once before the first measured scale.
    runtime.config.benchmark.warmup_runs = original_warmups
    first = run_benchmark(runtime, manifest, file_count=scales[0], record=False)
    runtime.config.benchmark.warmup_runs = 0
    try:
        remaining = [
            run_benchmark(runtime, manifest, file_count=size, record=False)
            for size in scales[1:]
        ]
    finally:
        runtime.config.benchmark.warmup_runs = original_warmups
    report = {
        "model": runtime.embedder.model_key,
        "scales": [first, *remaining],
    }
    save_benchmark_run(report, runtime.config, manifest, kind="scaling", scales=scales)
    return report
