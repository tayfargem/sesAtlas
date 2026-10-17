import csv
import tempfile
from collections import defaultdict
from pathlib import Path

from sa_app.config.assembly import ApplicationConfig
from sa_app.orchestration.services import create_services

from .runner import run_benchmark
from .store import save_benchmark_run


def _select_model(config: ApplicationConfig, key: str) -> ApplicationConfig:
    """Derive the benchmark config for one model key as an immutable copy."""
    if key.startswith("redimnet2_"):
        update = {"provider": "redimnet2", "model": key.removeprefix("redimnet2_")}
    elif key == "campplus":
        # Canonical variant name; the embedder resolves it to the snapshot
        # folder scripts/download_models.py creates (see the model table in
        # docs/architecture/configuration.md).
        update = {"provider": "campplus", "model": "3dspeaker_16k"}
    elif key == "ecapa":
        update = {"provider": "ecapa", "model": "speechbrain_voxceleb"}
    elif key == "fake_deterministic":
        update = {"provider": "fake", "model": "deterministic"}
    else:
        raise ValueError(f"Unsupported benchmark model key: {key}")
    return config.model_copy(update={"embedding": config.embedding.model_copy(update=update)})


def compare_models(
    base_config: ApplicationConfig,
    enrollment_manifest: Path,
    test_manifest: Path,
) -> dict:
    grouped: dict[str, list[str]] = defaultdict(list)
    display_names: dict[str, str | None] = {}
    with enrollment_manifest.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            grouped[row["speaker_id"]].append(row["path"])
            display_names[row["speaker_id"]] = row.get("display_name") or None
    reports = []
    with tempfile.TemporaryDirectory(prefix="speaker-benchmark-") as temporary:
        root = Path(temporary)
        for key in base_config.benchmark.models:
            config = _select_model(base_config, key)
            config = config.model_copy(
                update={
                    "paths": config.paths.model_copy(
                        update={
                            "database": root / key / "speakers.db",
                            "index": root / key / "speakers.faiss",
                            "enrollment": root / key / "enrollment",
                        }
                    )
                }
            )
            runtime = create_services(config)
            try:
                for speaker_id, files in grouped.items():
                    runtime.enrollment.enroll(speaker_id, files, display_names.get(speaker_id))
                reports.append(run_benchmark(runtime, test_manifest, record=False))
            finally:
                runtime.close()
    report = {"models": reports}
    save_benchmark_run(
        report,
        base_config,
        test_manifest,
        kind="model-comparison",
        enrollment_manifest=enrollment_manifest,
    )
    return report
