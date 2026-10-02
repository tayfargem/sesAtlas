"""Benchmark dataset discovery and run orchestration.

Shared by the REST endpoints (``sa_app.api.app``) and the server-rendered
operator UI (``sa_app.api.routers.ui``) so both start identical runs.
"""

from __future__ import annotations

import csv
import tempfile
from pathlib import Path
from typing import Any, cast

import numpy as np
import soundfile as sf

from sa_app.application.benchmark_config import apply_benchmark_overrides
from sa_app.application.benchmark_sources import write_benchmark_manifest
from sa_app.benchmark.runner import run_benchmark
from sa_app.config.assembly import ApplicationConfig
from sa_app.data_sources import folder_inventory
from sa_app.orchestration.services import create_services
from sa_speaker.config import MatchingMetric

from .helpers import ensure_allowed_data_path
from .jobs import JobHandle, JobManager

_SOURCE_WARNING = (
    "Aynı klasörün kayıt ve sorgu için kullanımı bağımsız model kalitesi ölçmez. "
    "Bilimsel sonuç için ayrı session/recording split manifesti kullanın."
)


def list_benchmark_datasets(data_sources: Any) -> dict[str, Any]:
    """CSVs under ``data/manifests`` plus every registered folder source."""
    roots = [Path("data/manifests")]
    roots.extend(
        Path(item["path"])
        for item in data_sources.list()
        if item.get("enabled") and item.get("sourceType") == "folder"
    )
    datasets: list[dict[str, Any]] = []
    for source in data_sources.list():
        if not source.get("enabled") or source.get("sourceType") != "folder":
            continue
        try:
            inventory = folder_inventory(Path(source["path"]))
        except (OSError, ValueError):
            # A registered folder that has since been moved or deleted must not
            # break the benchmark page; the operator can fix the source record.
            continue
        rows = sum(item["fileCount"] for item in inventory if item["speakerId"] != "unassigned")
        if rows:
            datasets.append(
                {
                    "name": f"{source['name']} · klasör veri seti",
                    "path": f"__source__:{source['id']}",
                    "rows": rows,
                    "columns": ["path", "speaker_id", "is_known"],
                    "existingAudioFiles": rows,
                    "ready": True,
                    "dataSourceId": source["id"],
                }
            )
    seen: set[Path] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.csv")):
            resolved = path.resolve()
            if resolved in seen or path.name.endswith(".example.csv"):
                continue
            seen.add(resolved)
            try:
                with resolved.open("r", encoding="utf-8", newline="") as handle:
                    reader = csv.DictReader(handle)
                    rows = list(reader)
                    columns = reader.fieldnames or []
                usable = "path" in columns and bool(
                    {"speaker_id", "expected_speaker"} & set(columns)
                )
                existing_audio = sum(
                    1 for row in rows if Path(row.get("path", "")).expanduser().is_file()
                )
                datasets.append(
                    {
                        "name": resolved.stem,
                        "path": str(resolved),
                        "rows": len(rows),
                        "columns": columns,
                        "existingAudioFiles": existing_audio,
                        "ready": usable and existing_audio == len(rows) and bool(rows),
                    }
                )
            except (OSError, UnicodeError, csv.Error):
                continue
    return {"datasets": datasets}


def resolve_benchmark_manifest(
    config: ApplicationConfig,
    data_sources: Any,
    dataset_path: str,
) -> tuple[Path, Path | None, list[str]]:
    """Map a dataset selection to a manifest CSV.

    ``__source__:<id>`` writes a temporary manifest from the folder inventory;
    anything else is treated as a CSV path under the allowed data roots.
    """
    warnings: list[str] = []
    if dataset_path.startswith("__source__:"):
        source_id = dataset_path.partition(":")[2]
        source = data_sources.get(source_id)
        ensure_allowed_data_path(source["path"], config.api.allowed_data_roots)
        if source["sourceType"] != "folder":
            raise ValueError("Benchmark source must be a folder")
        with tempfile.NamedTemporaryFile(
            mode="w", delete=False, suffix=".csv", encoding="utf-8", newline=""
        ) as handle:
            generated = Path(handle.name)
        speaker_pattern = data_sources.speaker_pattern(source_id)
        write_benchmark_manifest(
            generated,
            Path(source["path"]),
            folder_inventory(Path(source["path"]), speaker_pattern),
        )
        warnings.append(_SOURCE_WARNING)
        return generated, generated, warnings
    manifest = ensure_allowed_data_path(dataset_path, config.api.allowed_data_roots)
    return manifest, None, warnings


def execute_benchmark(
    config: ApplicationConfig,
    job_manager: JobManager | None,
    manifest: Path,
    options: dict[str, Any],
    *,
    handle: JobHandle | None = None,
) -> dict[str, Any]:
    own_handle = handle is None
    if own_handle:
        if job_manager is None:
            raise ValueError("job_manager is required when handle is not provided")
        handle = job_manager.begin("benchmark", 0, "Yapılandırma hazırlanıyor…")
    assert handle is not None
    try:
        try:
            candidate = apply_benchmark_overrides(config, options)
        except (TypeError, ValueError) as exc:
            handle.fail(str(exc))
            raise ValueError(str(exc)) from exc
        handle.update(current="Servisler/model yükleniyor…")
        runtime = create_services(candidate)
        try:
            handle.update(current="Koşum başlatılıyor…")

            def report_progress(done: int, total: int, current: str) -> None:
                handle.checkpoint()
                handle.update(done=done, total=total, current=Path(current).name)

            return run_benchmark(
                runtime,
                manifest,
                progress_cb=report_progress,
            )
        except Exception as exc:
            handle.fail(str(exc))
            raise
        finally:
            runtime.close()
    finally:
        if own_handle and job_manager is not None:
            job_manager.finish()


def run_builtin_smoke_benchmark(
    config: ApplicationConfig,
    job_manager: JobManager | None,
    options: dict[str, Any],
    *,
    handle: JobHandle | None = None,
) -> dict[str, Any]:
    """Run a deterministic, isolated end-to-end baseline without user data."""
    own_handle = handle is None
    if own_handle:
        if job_manager is None:
            raise ValueError("job_manager is required when handle is not provided")
        handle = job_manager.begin("benchmark", 4, "Hazır doğrulama hazırlanıyor…")
    assert handle is not None
    try:
        candidate = config.model_copy(deep=True)
        candidate.embedding.provider = "fake"
        candidate.embedding.model = "deterministic"
        candidate.embedding.window_seconds = 0.5
        candidate.embedding.window_hop_seconds = 0.25
        candidate.embedding.min_segment_seconds = 0.1
        candidate.vad.enabled = False
        candidate.diarization.enabled = False
        candidate.emotion.enabled = False
        candidate.search.backend = "numpy"
        candidate.search.metric = cast(MatchingMetric, str(options.get("metric", "cosine")))
        candidate.search.on_mismatch = "rebuild"
        profile = candidate.identification.profile_for(candidate.search.metric)
        profile.similarity_threshold = float(options.get("similarityThreshold", 0.7))
        profile.min_top1_top2_margin = float(options.get("margin", 0.0))
        if candidate.search.metric == "cosine":
            candidate.identification.similarity_threshold = profile.similarity_threshold
            candidate.identification.min_top1_top2_margin = profile.min_top1_top2_margin
        else:
            candidate.identification.metric_profiles[candidate.search.metric] = profile
        candidate.enrollment.min_total_speech_seconds = 0.1
        candidate.enrollment.min_reference_speech_seconds = 0.1
        candidate.enrollment.max_total_speech_seconds = 10.0
        # The synthetic 1 s clips would be rejected by the production duration/size
        # floors (60 s in config/base.yaml); the smoke run only proves the pipeline
        # is wired end to end, not that real audio meets registration policy.
        candidate.audio.min_file_duration_seconds = 0.0
        candidate.audio.min_file_size_bytes = 0
        candidate.benchmark.warmup_runs = int(options.get("warmupRuns", 0))
        candidate.benchmark.test_runs = int(options.get("testRuns", 4))
        return _builtin_smoke_body(candidate, options, handle)
    except Exception as exc:
        handle.fail(str(exc))
        raise
    finally:
        if own_handle and job_manager is not None:
            job_manager.finish()


def _builtin_smoke_body(
    candidate: ApplicationConfig, options: dict[str, Any], handle: Any
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="speaker-smoke-") as directory:
        root = Path(directory)
        candidate.paths.database = root / "baseline.db"
        candidate.paths.index = root / "baseline.index"
        candidate.paths.enrollment = root / "enrollment"
        candidate = ApplicationConfig.model_validate(candidate.model_dump())
        sample_rate = 16_000
        timeline = np.arange(sample_rate, dtype=np.float32) / sample_rate
        manifest_rows: list[tuple[Path, str, bool]] = []
        runtime = create_services(candidate)
        try:
            for speaker_id, frequency in (("baseline-a", 260.0), ("baseline-b", 610.0)):
                reference = root / f"{speaker_id}-reference.wav"
                query = root / f"{speaker_id}-query.wav"
                reference_samples = 0.35 * np.sin(2 * np.pi * frequency * timeline)
                sf.write(reference, reference_samples, sample_rate)
                sf.write(
                    query,
                    0.32 * np.sin(2 * np.pi * frequency * timeline + 0.15),
                    sample_rate,
                )
                runtime.enrollment.enroll(speaker_id, [reference])
                manifest_rows.append((query, speaker_id, True))
            unknown = root / "unknown.wav"
            sf.write(unknown, 0.35 * np.sin(2 * np.pi * 1200 * timeline), sample_rate)
            manifest_rows.extend([(unknown, "unknown", False), (unknown, "unknown", False)])
            manifest = root / "builtin-smoke.csv"
            with manifest.open("w", encoding="utf-8", newline="") as manifest_handle:
                writer = csv.writer(manifest_handle)
                writer.writerow(["path", "speaker_id", "is_known"])
                writer.writerows(manifest_rows)
            handle.update(total=candidate.benchmark.test_runs)

            def report_progress(done: int, total: int, current: str) -> None:
                handle.checkpoint()
                handle.advance(current=Path(current).name)

            return run_benchmark(
                runtime,
                manifest,
                progress_cb=report_progress,
            )
        finally:
            runtime.close()
