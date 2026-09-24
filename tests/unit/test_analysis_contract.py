"""The shared analysis request contract is deterministic and app-free."""

from pathlib import Path

import pytest
from fastapi import HTTPException

from speaker_recognition.api.analysis import (
    ANALYSIS_METRICS,
    ANALYSIS_OPERATIONS,
    batch_worker_operation,
    resolve_batch_entries,
    validate_json_batch,
)
from speaker_recognition.data_sources import DataSourceRegistry


def test_analysis_operations_map_public_tasks_to_worker_operations():
    assert ANALYSIS_OPERATIONS == {
        "identify": "identify_metrics",
        "verify": "verify",
        "process": "process",
        "emotion": "emotion",
        "transcribe": "transcribe",
    }
    assert ANALYSIS_METRICS == (None, "cosine", "l2", "hamming", "hybrid")


def test_batch_worker_operation_identify_honours_all_metrics_flag():
    assert batch_worker_operation("identify", False) == "identify"
    assert batch_worker_operation("identify", True) == "identify_metrics"
    assert batch_worker_operation("verify", True) == "verify"
    assert batch_worker_operation("emotion", True) == "emotion"
    with pytest.raises(HTTPException) as info:
        batch_worker_operation("diarize", False)
    assert info.value.status_code == 422


def test_validate_json_batch_accepts_data_source_body():
    operation, metric, speaker_id, all_metrics, source = validate_json_batch(
        {
            "operation": "identify",
            "source": {"type": "data-source", "id": "src"},
            "paths": ["a.wav", "b.wav"],
            "metric": "cosine",
            "allMetrics": True,
        }
    )
    assert operation == "identify"
    assert metric == "cosine"
    assert speaker_id is None
    assert all_metrics is True
    assert source == {"type": "data-source", "id": "src"}


@pytest.mark.parametrize(
    ("payload", "detail"),
    [
        (
            {"operation": "diarize", "source": {"type": "library"}, "paths": ["a.wav"]},
            "Unsupported operation",
        ),
        (
            {
                "operation": "identify",
                "source": {"type": "library"},
                "paths": ["a.wav"],
                "metric": "jaccard",
            },
            "Unsupported metric",
        ),
        (
            {"operation": "verify", "source": {"type": "library"}, "paths": ["a.wav"]},
            "speakerId is required for verify",
        ),
        (
            {"operation": "identify", "source": {"type": "library"}, "paths": []},
            "paths must be a non-empty list",
        ),
        ({"operation": "identify", "paths": ["a.wav"]}, "source.type is required"),
        (
            {"operation": "identify", "source": {"type": "  "}, "paths": ["a.wav"]},
            "source.type is required",
        ),
    ],
)
def test_validate_json_batch_rejects_bad_fields(payload, detail):
    with pytest.raises(HTTPException) as info:
        validate_json_batch(payload)
    assert info.value.status_code == 422
    assert detail in info.value.detail


def test_validate_json_batch_parses_all_metrics_leniently():
    def parse(payload):
        return validate_json_batch(
            {
                "operation": "identify",
                "source": {"type": "library"},
                "paths": ["a.wav"],
                **payload,
            }
        )[3]

    assert parse({"allMetrics": True}) is True
    assert parse({"allMetrics": "true"}) is True
    assert parse({"allMetrics": "yes"}) is True
    assert parse({"allMetrics": "on"}) is True
    assert parse({"allMetrics": "1"}) is True
    assert parse({"allMetrics": False}) is False
    assert parse({"allMetrics": "false"}) is False
    assert parse({"allMetrics": None}) is False
    assert parse({}) is False


def test_resolve_batch_entries_data_source_labels_relative_paths(tmp_path):
    root = tmp_path / "dataset"
    speaker = root / "SPK"
    speaker.mkdir(parents=True)
    (speaker / "a.wav").write_bytes(b"x")
    registry = DataSourceRegistry(tmp_path / "sources.json")
    source = registry.add("D", root, "folder")

    entries = resolve_batch_entries(
        {"type": "data-source", "id": source["id"]},
        ["SPK/a.wav"],
        data_sources=registry,
        ensure_allowed_data_path=lambda p: Path(p),
        store_root=tmp_path / "enrollment",
    )
    assert entries == [("SPK/a.wav", (root / "SPK" / "a.wav").resolve())]


def test_resolve_batch_entries_data_source_rejects_traversal(tmp_path):
    root = tmp_path / "dataset"
    (root / "SPK").mkdir(parents=True)
    (root / "SPK" / "a.wav").write_bytes(b"x")
    registry = DataSourceRegistry(tmp_path / "sources.json")
    source = registry.add("D", root, "folder")

    with pytest.raises(HTTPException) as info:
        resolve_batch_entries(
            {"type": "data-source", "id": source["id"]},
            ["../outside.wav"],
            data_sources=registry,
            ensure_allowed_data_path=lambda p: Path(p),
            store_root=tmp_path / "enrollment",
        )
    assert info.value.status_code == 422


def test_resolve_batch_entries_library_accepts_store_paths_and_rejects_outside(tmp_path):
    store_root = tmp_path / "enrollment"
    recording = store_root / "abc" / "model" / "ref1.wav"
    recording.parent.mkdir(parents=True)
    recording.write_bytes(b"x")
    registry = DataSourceRegistry(tmp_path / "sources.json")

    entries = resolve_batch_entries(
        {"type": "library"},
        [str(recording)],
        data_sources=registry,
        ensure_allowed_data_path=lambda p: Path(p),
        store_root=store_root,
    )
    assert entries == [("ref1.wav", recording)]

    with pytest.raises(HTTPException) as info:
        resolve_batch_entries(
            {"type": "library"},
            [str(tmp_path / "outside.wav")],
            data_sources=registry,
            ensure_allowed_data_path=lambda p: Path(p),
            store_root=store_root,
        )
    assert info.value.status_code == 422


def test_resolve_batch_entries_rejects_unknown_source_type(tmp_path):
    with pytest.raises(HTTPException) as info:
        resolve_batch_entries(
            {"type": "database"},
            ["a.wav"],
            data_sources=DataSourceRegistry(tmp_path / "sources.json"),
            ensure_allowed_data_path=lambda p: Path(p),
            store_root=tmp_path / "enrollment",
        )
    assert info.value.status_code == 422
    assert info.value.detail == "Unsupported source type"
