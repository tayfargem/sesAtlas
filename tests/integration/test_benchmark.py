import csv

from speaker_recognition.benchmark.comparison import compare_models


def test_same_files_are_compared_with_ephemeral_profiles(demo_config, tone_factory, tmp_path):
    a1 = tone_factory("a1.wav", 300)
    a2 = tone_factory("a2.wav", 300)
    enrollment = tmp_path / "enrollment.csv"
    with enrollment.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["speaker_id", "path"])
        writer.writeheader()
        writer.writerows(
            [{"speaker_id": "A", "path": str(a1)}, {"speaker_id": "A", "path": str(a2)}]
        )
    test = tmp_path / "test.csv"
    with test.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["speaker_id", "path", "is_known"])
        writer.writeheader()
        writer.writerow({"speaker_id": "A", "path": str(a1), "is_known": "true"})
    report = compare_models(demo_config, enrollment, test)
    assert report["models"][0]["model"] == "fake_deterministic"
    assert report["models"][0]["top1Accuracy"] == 1.0
