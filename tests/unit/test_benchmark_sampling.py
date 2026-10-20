from pathlib import Path

import numpy as np
import soundfile as sf

from sa_app.application.benchmark_sampling import (
    filter_rows,
    sample_rows,
    validate_scope,
)


def _tone(path: Path, seconds: float) -> None:
    rate = 16_000
    samples = 0.3 * np.sin(2 * np.pi * 440 * np.arange(int(rate * seconds)) / rate)
    sf.write(path, samples.astype(np.float32), rate)


def _rows(root: Path) -> list[dict]:
    rows = []
    for name, seconds in ("a.wav", 1.0), ("b.wav", 2.0), ("c.wav", 3.0):
        path = root / name
        _tone(path, seconds)
        rows.append({"path": str(path), "speaker_id": "spk", "is_known": "true"})
    return rows


def test_filter_rows_by_duration_and_size(tmp_path):
    rows = _rows(tmp_path)
    kept = filter_rows(rows, min_duration_seconds=1.5, max_duration_seconds=3.0)
    assert [Path(r["path"]).name for r in kept] == ["b.wav", "c.wav"]
    big = filter_rows(rows, min_size_bytes=10**9)
    assert big == []


def test_sample_rows_groups_by_speaker(tmp_path):
    rows = _rows(tmp_path)
    rows += [dict(row, speaker_id="other") for row in rows[:1]]
    picked = sample_rows(rows, per_speaker=1, strategy="alphabetical")
    speakers = sorted(r["speaker_id"] for r in picked)
    assert speakers == ["other", "spk"]


def test_sample_rows_longest_and_median(tmp_path):
    rows = _rows(tmp_path)
    longest = sample_rows(rows, per_speaker=1, strategy="longest")
    assert Path(longest[0]["path"]).name == "c.wav"
    median = sample_rows(rows, per_speaker=1, strategy="median")
    assert Path(median[0]["path"]).name == "b.wav"


def test_sample_rows_alphabetical_first_n(tmp_path):
    rows = _rows(tmp_path)
    picked = sample_rows(rows, per_speaker=2, strategy="alphabetical")
    assert [Path(r["path"]).name for r in picked] == ["a.wav", "b.wav"]


def test_sample_rows_max_files_round_robin(tmp_path):
    rows = _rows(tmp_path)
    rows += [dict(row, speaker_id="other") for row in rows[:2]]
    picked = sample_rows(rows, strategy="alphabetical", limit_kind="max_files", limit_value=3.0)
    assert len(picked) == 3
    speakers = {r["speaker_id"] for r in picked}
    assert speakers == {"other", "spk"}


def test_sample_rows_max_duration_budget(tmp_path):
    rows = _rows(tmp_path)
    picked = sample_rows(
        rows, strategy="alphabetical", limit_kind="max_duration_seconds", limit_value=4.0
    )
    total = sum(float(__import__("soundfile").info(r["path"]).duration) for r in picked)
    assert total <= 4.0 + 1.0
    assert picked  # non-empty even if first file alone exceeds the budget


def test_validate_scope_rejects_bad_values():
    validate_scope({"mode": "sample", "strategy": "longest", "samplesPerSpeaker": "3"})
    for bad in (
        {"mode": "sideways"},
        {"mode": "sample", "strategy": "random"},
        {"mode": "sample", "samplesPerSpeaker": "0"},
        {"mode": "sample", "minDurationSeconds": "-1"},
    ):
        try:
            validate_scope(bad)
        except ValueError:
            pass
        else:  # pragma: no cover
            raise AssertionError(f"{bad} was accepted")
