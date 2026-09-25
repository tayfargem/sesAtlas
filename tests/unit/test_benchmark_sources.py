import csv

from speaker_recognition.application.benchmark_sources import write_benchmark_manifest


def test_write_benchmark_manifest_maps_speakers_and_skips_unassigned(tmp_path):
    destination = tmp_path / "nested" / "manifest.csv"
    source = tmp_path / "audio"
    result = write_benchmark_manifest(
        destination,
        source,
        [
            {"speakerId": "A", "files": ["a.wav", "nested/b.wav"]},
            {"speakerId": "unassigned", "files": ["ignored.wav"]},
        ],
    )

    assert result == destination
    with destination.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows == [
        {"path": str(source / "a.wav"), "speaker_id": "A", "is_known": "true"},
        {"path": str(source / "nested/b.wav"), "speaker_id": "A", "is_known": "true"},
    ]
