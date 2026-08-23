import csv
import itertools
from pathlib import Path
from time import perf_counter

from speaker_recognition.exceptions import InvalidAudioError, NoSpeechDetectedError
from speaker_recognition.pipeline.factory import ApplicationServices

from .metrics import latency_percentiles
from .store import save_benchmark_run


def _run_rows(runtime: ApplicationServices, rows: list[dict]) -> dict:
    latencies: list[float] = []
    correct = known = unknown = rejected_unknown = false_identifications = processing_errors = 0
    audio_seconds = 0.0
    wall_start = perf_counter()
    for row in rows:
        is_known = row.get("is_known", "true").lower() == "true"
        if is_known:
            known += 1
        else:
            unknown += 1
        start = perf_counter()
        try:
            result = runtime.pipeline.process(row["path"])
        except (InvalidAudioError, NoSpeechDetectedError):
            processing_errors += 1
            latencies.append((perf_counter() - start) * 1000)
            continue
        latencies.append((perf_counter() - start) * 1000)
        speaker = result.speakers[0] if result.speakers else None
        if is_known:
            expected = row.get("speaker_id") or row.get("expected_speaker")
            if not expected:
                raise ValueError("Benchmark rows require speaker_id or expected_speaker")
            if speaker and speaker.identity == expected:
                correct += 1
        else:
            if speaker and speaker.decision == "UNKNOWN":
                rejected_unknown += 1
            elif speaker:
                false_identifications += 1
        audio_seconds += sum(item.speech_duration_seconds for item in result.speakers)
    wall = perf_counter() - wall_start
    report = {
        "model": runtime.embedder.model_key,
        "files": len(rows),
        "top1Accuracy": correct / known if known else 0.0,
        "knownRecall": correct / known if known else 0.0,
        "unknownRejectionRate": rejected_unknown / unknown if unknown else 0.0,
        "falseIdentificationRate": false_identifications / unknown if unknown else 0.0,
        "processingErrors": processing_errors,
        "processingErrorRate": processing_errors / len(rows) if rows else 0.0,
        **latency_percentiles(latencies),
        "wallClockSeconds": wall,
        "rtf": wall / audio_seconds if audio_seconds else 0.0,
        "filesPerSecond": len(rows) / wall if wall else 0.0,
        "audioSecondsPerSecond": audio_seconds / wall if wall else 0.0,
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
    report = _run_rows(runtime, rows)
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
