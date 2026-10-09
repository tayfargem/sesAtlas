import json

import numpy as np

from sa_app.benchmark.two_speaker import (
    evaluate_second_speaker_recall,
    evaluate_speaker_counts,
    synthesize_two_speaker_mix,
)
from scripts.evaluate_two_speaker import load_manifest


def test_evaluate_speaker_counts():
    hyp = [2, 2, 1, 3]
    ref = [2, 2, 2, 3]
    correct, acc = evaluate_speaker_counts(hyp, ref)
    assert correct == 3
    assert acc == 0.75


def test_evaluate_second_speaker_recall():
    hyp = [2, 1, 2, 1]
    expected_two = [True, True, True, False]
    detected, expected, recall = evaluate_second_speaker_recall(hyp, expected_two)
    assert detected == 2
    assert expected == 3
    assert np.isclose(recall, 2 / 3)


def test_synthesize_two_speaker_mix():
    sr = 16000
    s1 = np.ones(sr, dtype=np.float32) * 0.5
    s2 = np.ones(sr, dtype=np.float32) * 0.3
    mix, segments = synthesize_two_speaker_mix(s1, s2, sr, overlap_ratio=0.5)
    assert mix.ndim == 1
    assert len(segments) == 2
    assert segments[0].speaker_label == "SPEAKER_00"
    assert segments[1].speaker_label == "SPEAKER_01"


def test_load_manifest_json(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps([{"file": "a.wav", "expected_speakers": 2}]), encoding="utf-8")
    records = load_manifest(manifest)
    assert len(records) == 1
    assert records[0]["file"] == "a.wav"
