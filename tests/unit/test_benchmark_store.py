import json

from speaker_recognition.benchmark.store import (
    list_benchmark_runs,
    load_benchmark_run,
    save_benchmark_run,
)


def test_benchmark_run_records_dataset_configuration_and_metrics(demo_config, tmp_path):
    manifest = tmp_path / "test.csv"
    manifest.write_text(
        "speaker_id,path,is_known\nA,a.wav,true\nB,b.wav,false\n",
        encoding="utf-8",
    )
    report = {
        "model": "fake_deterministic",
        "files": 2,
        "top1Accuracy": 0.5,
        "p95LatencyMs": 12.0,
        "wallClockSeconds": 0.25,
    }

    record = save_benchmark_run(report, demo_config, manifest)
    records = list_benchmark_runs(demo_config.benchmark.history_directory)

    assert records[0]["id"] == record["id"]
    assert records[0]["scope"]["testDataset"]["rows"] == 2
    assert records[0]["scope"]["configuration"]["embedding"]["provider"] == "fake"
    assert records[0]["report"]["top1Accuracy"] == 0.5
    saved = list(demo_config.benchmark.history_directory.glob("*.json"))
    assert len(saved) == 1
    assert json.loads(saved[0].read_text(encoding="utf-8"))["schemaVersion"] == 1


def test_benchmark_run_can_be_loaded_by_id(demo_config, tmp_path):
    manifest = tmp_path / "test.csv"
    manifest.write_text("speaker_id,path,is_known\nA,a.wav,true\n", encoding="utf-8")
    record = save_benchmark_run(
        {"model": "fake_deterministic", "files": 1, "wallClockSeconds": 0.1},
        demo_config,
        manifest,
    )

    loaded = load_benchmark_run(demo_config.benchmark.history_directory, record["id"])

    assert loaded is not None
    assert loaded["id"] == record["id"]
    assert load_benchmark_run(demo_config.benchmark.history_directory, "missing") is None
    assert load_benchmark_run(demo_config.benchmark.history_directory, "../escape") is None
    assert load_benchmark_run(demo_config.benchmark.history_directory, "not-a-valid-id!") is None
