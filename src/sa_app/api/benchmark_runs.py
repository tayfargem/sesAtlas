"""Benchmark dataset discovery and run orchestration.

Shared by the REST endpoints (``sa_app.api.app``) and the server-rendered
operator UI (``sa_app.api.routers.ui``) so both start identical runs.
"""

from __future__ import annotations

import csv
import tempfile
from pathlib import Path
from typing import Any, cast, get_args

import numpy as np
import soundfile as sf

from sa_app.application.benchmark_config import apply_benchmark_overrides, override_metric_profile
from sa_app.application.benchmark_sampling import filter_rows, sample_rows, validate_scope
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


def _apply_scope_to_rows(
    rows: list[dict[str, Any]], scope: dict[str, Any] | None
) -> list[dict[str, Any]]:
    """Filter first, then sample per speaker — filter criteria always win."""
    if not scope or str(scope.get("mode", "full")) != "sample":
        return rows
    validate_scope(scope)
    filtered = filter_rows(
        rows,
        min_duration_seconds=_optional_float(scope.get("minDurationSeconds")),
        max_duration_seconds=_optional_float(scope.get("maxDurationSeconds")),
        min_size_bytes=_optional_int(scope.get("minSizeBytes")),
    )
    per_speaker_raw = scope.get("samplesPerSpeaker")
    per_speaker = int(str(per_speaker_raw)) if per_speaker_raw not in (None, "") else None
    limit_kind = str(scope.get("limitKind") or "per_speaker")
    limit_raw = scope.get("limitValue")
    limit_value = (
        float(str(limit_raw))
        if limit_raw not in (None, "")
        else (float(per_speaker) if per_speaker is not None else None)
    )
    strategy = str(scope.get("strategy") or "alphabetical")
    if strategy not in ("longest", "median", "alphabetical"):
        raise ValueError(f"Unknown sample strategy: {strategy}")
    return sample_rows(
        filtered,
        per_speaker=per_speaker,
        strategy=strategy,  # type: ignore[arg-type]
        limit_kind=limit_kind,
        limit_value=limit_value,
    )


def _optional_float(value: Any) -> float | None:
    return None if value in (None, "") else float(value)


def _optional_int(value: Any) -> int | None:
    return None if value in (None, "") else int(value)


def resolve_benchmark_manifest(
    config: ApplicationConfig,
    data_sources: Any,
    dataset_path: str,
    *,
    scope: dict[str, Any] | None = None,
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
        root = Path(source["path"])
        inventory = folder_inventory(root, speaker_pattern)
        if scope and str(scope.get("mode", "full")) == "sample":
            flat_rows = [
                {"path": str(root / rel), "speaker_id": item["speakerId"]}
                for item in inventory
                for rel in item["files"]
            ]
            selected = _apply_scope_to_rows(flat_rows, scope)
            grouped: dict[str, list[str]] = {}
            for row in selected:
                grouped.setdefault(row["speaker_id"], []).append(
                    str(Path(row["path"]).relative_to(root))
                )
            inventory = [
                {"speakerId": speaker_id, "files": files}
                for speaker_id, files in sorted(grouped.items())
            ]
            if not selected:
                raise ValueError("The benchmark scope filtered out every file in this source")
        write_benchmark_manifest(generated, root, inventory)
        warnings.append(_SOURCE_WARNING)
        return generated, generated, warnings
    manifest = ensure_allowed_data_path(dataset_path, config.api.allowed_data_roots)
    if scope and str(scope.get("mode", "full")) == "sample":
        with manifest.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        selected = _apply_scope_to_rows(rows, scope)
        if not selected:
            raise ValueError("The benchmark scope filtered out every manifest row")
        with tempfile.NamedTemporaryFile(
            mode="w", delete=False, suffix=".csv", encoding="utf-8", newline=""
        ) as handle:
            generated = Path(handle.name)
            fieldnames = list(rows[0].keys()) if rows else ["path", "speaker_id", "is_known"]
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(selected)
        return generated, generated, warnings
    return manifest, None, warnings


def begin_benchmark_job(job_manager: JobManager, *, builtin_smoke: bool) -> JobHandle:
    """Begin a benchmark job with the parameters both entry points share.

    The built-in smoke check announces its fixed four runs; a dataset run
    starts at zero because the manifest decides the length later.
    """
    if builtin_smoke:
        return job_manager.begin(
            "benchmark",
            4,
            "Hazır doğrulama hazırlanıyor…",
            controllable=True,
            job_class="writer",
        )
    return job_manager.begin(
        "benchmark",
        0,
        "Yapılandırma hazırlanıyor…",
        controllable=True,
        job_class="writer",
    )


def execute_benchmark(
    config: ApplicationConfig,
    job_manager: JobManager | None,
    manifest: Path,
    options: dict[str, Any],
    *,
    handle: JobHandle | None = None,
    job_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    own_handle = handle is None
    if own_handle:
        if job_manager is None:
            raise ValueError("job_manager is required when handle is not provided")
        handle = begin_benchmark_job(job_manager, builtin_smoke=False)
        # The REST endpoint stores the request values it launched with right
        # after its own begin; a caller that passes a handle owns that already.
        if job_config is not None:
            handle.set_config(job_config)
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
            job_manager.finish(handle.job_id)


def run_builtin_smoke_benchmark(
    config: ApplicationConfig,
    job_manager: JobManager | None,
    options: dict[str, Any],
    *,
    handle: JobHandle | None = None,
    job_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run a deterministic, isolated end-to-end baseline without user data."""
    own_handle = handle is None
    if own_handle:
        if job_manager is None:
            raise ValueError("job_manager is required when handle is not provided")
        handle = begin_benchmark_job(job_manager, builtin_smoke=True)
        if job_config is not None:
            handle.set_config(job_config)
    assert handle is not None
    try:
        metric_value = str(options.get("metric", "cosine"))
        if metric_value not in get_args(MatchingMetric):
            # profile_for would raise a bare KeyError on an unknown metric;
            # surface it as a validation error and fail the job cleanly.
            raise ValueError(f"Unsupported metric: {metric_value!r}")
        # The trees are frozen, so the isolated smoke configuration is one
        # immutable derivation instead of twenty assignments into a copy.
        candidate = config.model_copy(
            update={
                "embedding": config.embedding.model_copy(
                    update={
                        "provider": "fake",
                        "model": "deterministic",
                        "window_seconds": 0.5,
                        "window_hop_seconds": 0.25,
                        "min_segment_seconds": 0.1,
                    }
                ),
                "vad": config.vad.model_copy(update={"enabled": False}),
                "diarization": config.diarization.model_copy(update={"enabled": False}),
                "emotion": config.emotion.model_copy(update={"enabled": False}),
                "search": config.search.model_copy(
                    update={
                        "backend": "numpy",
                        "metric": cast(MatchingMetric, metric_value),
                        "on_mismatch": "rebuild",
                    }
                ),
                "identification": override_metric_profile(
                    config.identification,
                    metric_value,
                    {
                        "similarity_threshold": float(options.get("similarityThreshold", 0.7)),
                        "min_top1_top2_margin": float(options.get("margin", 0.0)),
                    },
                ),
                "enrollment": config.enrollment.model_copy(
                    update={
                        "min_total_speech_seconds": 0.1,
                        "min_reference_speech_seconds": 0.1,
                        "max_total_speech_seconds": 10.0,
                    }
                ),
                # The synthetic 1 s clips would be rejected by the production duration/size
                # floors (60 s in config/base.yaml); the smoke run only proves the pipeline
                # is wired end to end, not that real audio meets registration policy.
                "audio": config.audio.model_copy(
                    update={"min_file_duration_seconds": 0.0, "min_file_size_bytes": 0}
                ),
                "benchmark": config.benchmark.model_copy(
                    update={
                        "warmup_runs": int(options.get("warmupRuns", 0)),
                        "test_runs": int(options.get("testRuns", 4)),
                    }
                ),
            }
        )
        return _builtin_smoke_body(candidate, options, handle)
    except (KeyError, TypeError, ValueError) as exc:
        handle.fail(str(exc))
        raise ValueError(str(exc)) from exc
    except Exception as exc:
        handle.fail(str(exc))
        raise
    finally:
        if own_handle and job_manager is not None:
            job_manager.finish(handle.job_id)


def _builtin_smoke_body(
    candidate: ApplicationConfig, options: dict[str, Any], handle: Any
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="speaker-smoke-") as directory:
        root = Path(directory)
        candidate = candidate.model_copy(
            update={
                "paths": candidate.paths.model_copy(
                    update={
                        "database": root / "baseline.db",
                        "index": root / "baseline.index",
                        "enrollment": root / "enrollment",
                    }
                )
            }
        )
        candidate = ApplicationConfig.model_validate(candidate.model_dump())
        sample_rate = 16_000
        timeline = np.arange(sample_rate, dtype=np.float32) / sample_rate
        manifest_rows: list[dict[str, Any]] = []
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
                manifest_rows.append(
                    {"path": str(query), "speaker_id": speaker_id, "is_known": "true"}
                )
            unknown = root / "unknown.wav"
            sf.write(unknown, 0.35 * np.sin(2 * np.pi * 1200 * timeline), sample_rate)
            manifest_rows.extend(
                [
                    {"path": str(unknown), "speaker_id": "unknown", "is_known": "false"},
                    {"path": str(unknown), "speaker_id": "unknown", "is_known": "false"},
                ]
            )
            manifest = root / "builtin-smoke.csv"
            with manifest.open("w", encoding="utf-8", newline="") as manifest_handle:
                writer = csv.DictWriter(
                    manifest_handle, fieldnames=["path", "speaker_id", "is_known"]
                )
                writer.writeheader()
                selected = _apply_scope_to_rows(manifest_rows, options.get("scope"))
                if not selected:
                    raise ValueError("The benchmark scope filtered out every smoke row")
                writer.writerows(selected)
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
