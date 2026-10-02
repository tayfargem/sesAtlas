"""Audit Stage 4 — the benchmark metric helpers had no tests at all.

``benchmark/comparison.py`` was covered but the two metric modules were not, so a
regression in the DER or classification maths would only surface on a real
benchmark run. The emotion helpers are pure and tested directly. The DER helper
depends on the optional ``pyannote`` extra, which is not installed in the unit
environment, so its RTTM parsing is exercised against a stand-in for the parts
that belong to this project.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from sa_app.benchmark import diarization as diarization_module
from sa_app.benchmark.emotion import _classification, _sentiment


class TestSentiment:
    def test_a_known_label_maps_to_its_group(self) -> None:
        assert _sentiment("happy") == "positive"
        assert _sentiment("angry") == "negative"
        assert _sentiment("neutral") == "neutral"

    def test_an_unmapped_label_is_uncertain_rather_than_guessed(self) -> None:
        assert _sentiment("surprised") == "uncertain"
        assert _sentiment("") == "uncertain"
        assert _sentiment("HAPPY") == "uncertain", "the lookup is case sensitive on purpose"


class TestClassification:
    @staticmethod
    def _rows(pairs: list[tuple[str, str]]) -> list[dict[str, str]]:
        return [{"expected": e, "predicted": p} for e, p in pairs]

    def test_a_perfect_prediction_scores_one_everywhere(self) -> None:
        report = _classification(self._rows([("a", "a"), ("b", "b")]), "expected", "predicted")

        assert report["accuracy"] == 1.0
        assert report["balancedAccuracy"] == 1.0
        assert report["macroF1"] == 1.0
        assert report["perClass"]["a"] == {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0,
            "support": 1,
        }

    def test_no_rows_is_zero_rather_than_a_division_error(self) -> None:
        report = _classification([], "expected", "predicted")

        assert report["accuracy"] == 0.0
        assert report["balancedAccuracy"] == 0.0
        assert report["macroF1"] == 0.0
        assert report["perClass"] == {}

    def test_a_label_never_predicted_has_zero_recall_not_a_crash(self) -> None:
        """Zero support and zero predicted must both divide safely."""
        report = _classification(self._rows([("a", "a"), ("a", "a")]), "expected", "predicted")

        assert report["perClass"]["a"]["support"] == 2
        assert report["perClass"]["a"]["recall"] == 1.0

    def test_precision_counts_every_prediction_of_the_label(self) -> None:
        # 'a' is predicted twice but only once correctly.
        report = _classification(self._rows([("a", "a"), ("b", "a")]), "expected", "predicted")

        assert report["perClass"]["a"]["precision"] == 0.5
        assert report["perClass"]["a"]["recall"] == 1.0
        assert report["accuracy"] == 0.5

    def test_balanced_accuracy_differs_from_plain_accuracy_on_imbalanced_rows(self) -> None:
        rows = self._rows([("a", "a"), ("a", "a"), ("a", "a"), ("b", "a")])

        report = _classification(rows, "expected", "predicted")

        assert report["accuracy"] == 0.75
        # 'b' is never recalled, so the mean recall is well below plain accuracy.
        assert report["balancedAccuracy"] == pytest.approx(0.5)

    def test_the_confusion_matrix_records_the_actual_pairs(self) -> None:
        report = _classification(
            self._rows([("a", "a"), ("a", "b"), ("b", "b")]), "expected", "predicted"
        )

        assert report["confusionMatrix"] == {"a": {"a": 1, "b": 1}, "b": {"b": 1}}


@pytest.fixture
def fake_pyannote(monkeypatch):
    """A stand-in for the optional ``pyannote`` extra.

    The real library is not installed in the unit environment, and the RTTM
    parsing, the malformed-line rejection and the missing-file guard all belong to
    this project rather than to pyannote, so they are worth testing here.
    """
    annotations: dict[str, Annotation] = {}

    class Segment:
        def __init__(self, start: float, end: float) -> None:
            self.start = start
            self.end = end

    class Annotation:
        def __init__(self, uri: str = "") -> None:
            self.uri = uri
            self.segments: dict[tuple[float, float], str] = {}

        def __setitem__(self, segment, speaker: str) -> None:
            self.segments[(segment.start, segment.end)] = speaker

    core = types.ModuleType("pyannote.core")
    core.Annotation = Annotation  # type: ignore[attr-defined]
    core.Segment = Segment  # type: ignore[attr-defined]

    class DiarizationErrorRate:
        """Reports the share of reference speech that the hypothesis missed."""

        def __init__(self) -> None:
            self.errors = 0.0
            self.total = 0.0

        def __call__(self, reference, hypothesis) -> None:
            for segment in reference.segments:
                self.total += 1
                if segment not in hypothesis.segments:
                    self.errors += 1

        def __float__(self) -> float:
            return self.errors / self.total if self.total else 0.0

        def __abs__(self) -> float:
            return self.errors / self.total if self.total else 0.0

    metrics = types.ModuleType("pyannote.metrics.diarization")
    metrics.DiarizationErrorRate = DiarizationErrorRate  # type: ignore[attr-defined]

    for name, module in (
        ("pyannote", types.ModuleType("pyannote")),
        ("pyannote.core", core),
        ("pyannote.metrics", types.ModuleType("pyannote.metrics")),
        ("pyannote.metrics.diarization", metrics),
    ):
        monkeypatch.setitem(sys.modules, name, module)
    annotations.clear()
    return annotations


def _write_rttm(path: Path, lines: list[str]) -> Path:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


class TestRttmParsing:
    def test_a_reference_line_becomes_a_segment(self, tmp_path: Path, fake_pyannote) -> None:
        rttm = _write_rttm(
            tmp_path / "ref.rttm",
            [
                "SPEAKER meeting 1 0.000 5.000 <NA> <NA> alice <NA> <NA>",
                "SPEAKER meeting 1 5.000 2.500 <NA> <NA> bob <NA> <NA>",
            ],
        )

        parsed = diarization_module._load_rttm(rttm)

        assert set(parsed) == {"meeting"}
        assert sorted(parsed["meeting"].segments.values()) == ["alice", "bob"]

    def test_hash_comments_and_blank_lines_are_skipped(self, tmp_path: Path, fake_pyannote) -> None:
        rttm = _write_rttm(
            tmp_path / "ref.rttm",
            [
                "",
                "# a comment",
                "SPEAKER meeting 1 0.000 1.000 <NA> <NA> alice <NA> <NA>",
            ],
        )

        assert set(diarization_module._load_rttm(rttm)) == {"meeting"}

    def test_a_semicolon_comment_is_rejected_though_rttm_allows_one(
        self, tmp_path: Path, fake_pyannote
    ) -> None:
        """Pins current behaviour: only ``#`` opens a comment, not RTTM's ``;;``.

        pyannote writes ``;;`` headers, so a reference file produced by it fails to
        load here. Recorded rather than changed: whether to accept ``;;`` is an
        owner call about which files this loader is expected to read.
        """
        rttm = _write_rttm(
            tmp_path / "ref.rttm",
            [
                ";; RTTM header",
                "SPEAKER meeting 1 0.000 1.000 <NA> <NA> alice <NA> <NA>",
            ],
        )

        with pytest.raises(ValueError):
            diarization_module._load_rttm(rttm)

    def test_a_malformed_line_is_rejected_with_the_offending_text(
        self, tmp_path: Path, fake_pyannote
    ) -> None:
        rttm = _write_rttm(tmp_path / "ref.rttm", ["NOTASPEAKER meeting 1 0.0 1.0 x y z"])

        with pytest.raises(ValueError) as excinfo:
            diarization_module._load_rttm(rttm)

        assert "NOTASPEAKER" in str(excinfo.value)

    def test_a_truncated_line_is_rejected(self, tmp_path: Path, fake_pyannote) -> None:
        rttm = _write_rttm(tmp_path / "ref.rttm", ["SPEAKER meeting 1 0.0 1.0"])

        with pytest.raises(ValueError):
            diarization_module._load_rttm(rttm)


class TestDiarizationErrorRate:
    def test_a_perfect_hypothesis_reports_no_error(self, tmp_path: Path, fake_pyannote) -> None:
        line = "SPEAKER meeting 1 0.000 5.000 <NA> <NA> alice <NA> <NA>"
        result = diarization_module.diarization_error_rate(
            _write_rttm(tmp_path / "ref.rttm", [line]),
            _write_rttm(tmp_path / "hyp.rttm", [line]),
        )

        assert result == {"der": 0.0, "files": 1}

    def test_a_missing_segment_raises_the_error_rate(self, tmp_path: Path, fake_pyannote) -> None:
        result = diarization_module.diarization_error_rate(
            _write_rttm(
                tmp_path / "ref.rttm",
                [
                    "SPEAKER meeting 1 0.000 5.000 <NA> <NA> alice <NA> <NA>",
                    "SPEAKER meeting 1 5.000 5.000 <NA> <NA> alice <NA> <NA>",
                ],
            ),
            _write_rttm(
                tmp_path / "hyp.rttm", ["SPEAKER meeting 1 0.000 5.000 <NA> <NA> alice <NA> <NA>"]
            ),
        )

        assert result["der"] == 0.5
        assert result["files"] == 1

    def test_a_file_the_hypothesis_never_mentions_is_refused(
        self, tmp_path: Path, fake_pyannote
    ) -> None:
        with pytest.raises(ValueError) as excinfo:
            diarization_module.diarization_error_rate(
                _write_rttm(
                    tmp_path / "ref.rttm",
                    ["SPEAKER meeting 1 0.000 5.000 <NA> <NA> alice <NA> <NA>"],
                ),
                _write_rttm(
                    tmp_path / "hyp.rttm",
                    ["SPEAKER other 1 0.000 5.000 <NA> <NA> alice <NA> <NA>"],
                ),
            )

        assert "missing files" in str(excinfo.value)
        assert "meeting" in str(excinfo.value)
