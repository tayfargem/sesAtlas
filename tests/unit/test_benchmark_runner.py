from types import SimpleNamespace

import pytest

from sa_app.benchmark.runner import _run_rows, run_benchmark
from sa_core.exceptions import ModelUnavailableError, NoSpeechDetectedError


def _candidate(speaker_id, score):
    return SimpleNamespace(speaker_id=speaker_id, score=score)


def _speaker_result(
    *,
    identity,
    decision,
    reason=None,
    similarity=None,
    candidates=(),
    duration=0.5,
):
    return SimpleNamespace(
        identity=identity,
        decision=decision,
        reason=reason,
        similarity=similarity,
        candidates=list(candidates),
        speech_duration_seconds=duration,
    )


def _runtime(pipeline, enrolled=()):
    return SimpleNamespace(
        pipeline=pipeline,
        embedder=SimpleNamespace(model_key="test_model"),
        repository=SimpleNamespace(
            list_profiles=lambda model_key: [
                SimpleNamespace(speaker_id=speaker) for speaker in enrolled
            ]
        ),
    )


def test_expected_processing_errors_are_counted_without_stopping_benchmark():
    class FailingPipeline:
        def process(self, path):
            raise NoSpeechDetectedError(f"No usable speech in {path}")

    runtime = _runtime(FailingPipeline())
    rows = [
        {"speaker_id": "known", "path": "known.wav", "is_known": "true"},
        {"speaker_id": "unknown", "path": "unknown.wav", "is_known": "false"},
    ]
    ticks: list[tuple[int, int, str]] = []

    def tick(done: int, total: int, current: str) -> None:
        ticks.append((done, total, current))

    report = _run_rows(runtime, rows, tick)

    assert report["files"] == 2
    assert report["processingErrors"] == 2
    assert report["processingErrorRate"] == 1.0
    assert report["top1Accuracy"] == 0.0
    assert report["unknownRejectionRate"] == 0.0
    assert report["failedFiles"][0]["path"] == "known.wav"
    assert report["catalog"]["coverage"]["expectedCount"] == 1
    assert [(done, total) for done, total, _ in ticks] == [(0, 2), (1, 2), (2, 2)]
    assert ticks[0][2] == ""
    assert {current for _, _, current in ticks[1:]} == {"known.wav", "unknown.wav"}


def test_systemic_model_errors_are_not_hidden_as_file_errors():
    class UnavailablePipeline:
        def process(self, path):
            raise ModelUnavailableError(f"Model unavailable while processing {path}")

    runtime = _runtime(UnavailablePipeline())

    with pytest.raises(ModelUnavailableError):
        _run_rows(
            runtime,
            [{"speaker_id": "known", "path": "known.wav", "is_known": "true"}],
        )


def test_known_row_without_detected_speaker_is_counted_and_not_crashing():
    class EmptyPipeline:
        def process(self, path):
            return SimpleNamespace(speakers=[])

    runtime = _runtime(EmptyPipeline(), enrolled=["A"])
    rows = [{"speaker_id": "A", "path": "a1.wav", "is_known": "true"}]

    report = _run_rows(runtime, rows)

    assert report["knownRows"] == 1
    assert report["top1Accuracy"] == 0.0
    assert report["decisionReasons"] == {"NO_SPEAKER": 1}
    assert report["similarityStats"]["mean"] is None


def test_known_row_without_detected_speaker_still_reports_progress():
    class EmptyPipeline:
        def process(self, path):
            return SimpleNamespace(speakers=[])

    runtime = _runtime(EmptyPipeline(), enrolled=["A"])
    rows = [
        {"speaker_id": "A", "path": "a1.wav", "is_known": "true"},
        {"speaker_id": "A", "path": "a2.wav", "is_known": "true"},
    ]
    ticks: list[tuple[int, int, str]] = []

    def tick(done: int, total: int, current: str) -> None:
        ticks.append((done, total, current))

    report = _run_rows(runtime, rows, tick)

    assert report["decisionReasons"] == {"NO_SPEAKER": 2}
    assert [(done, total) for done, total, _ in ticks] == [(0, 2), (1, 2), (2, 2)]


def test_benchmark_warmup_survives_a_bad_first_row(tmp_path):
    class FailingFirstRow:
        def __init__(self):
            self.processed: list[str] = []

        def process(self, path):
            self.processed.append(path)
            if path.endswith("bad.wav"):
                raise NoSpeechDetectedError("No usable speech")
            return SimpleNamespace(speakers=[])

    pipeline = FailingFirstRow()
    runtime = SimpleNamespace(
        pipeline=pipeline,
        embedder=SimpleNamespace(model_key="test_model"),
        repository=SimpleNamespace(list_profiles=lambda model_key: []),
        config=SimpleNamespace(benchmark=SimpleNamespace(warmup_runs=1)),
    )
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "speaker_id,path,is_known\nA,bad.wav,true\nA,good.wav,true\n",
        encoding="utf-8",
    )

    report = run_benchmark(runtime, manifest, record=False)

    assert report["files"] == 2
    assert report["processingErrors"] == 1
    assert report["decisionReasons"] == {"NO_SPEAKER": 1}
    # The warmup fell through the bad first row to a processable one.
    assert pipeline.processed[:2] == ["bad.wav", "good.wav"]
    assert {item["speakerId"]: item for item in report["perSpeaker"]}["A"]["attempts"] == 1


def test_unknown_row_without_detected_speaker_counts_as_rejected():
    class EmptyPipeline:
        def process(self, path):
            return SimpleNamespace(speakers=[])

    runtime = _runtime(EmptyPipeline(), enrolled=["A"])
    rows = [{"speaker_id": "ghost", "path": "u.wav", "is_known": "false"}]

    report = _run_rows(runtime, rows)

    assert report["unknownRows"] == 1
    assert report["unknownRejectionRate"] == 1.0
    assert report["falseIdentificationRate"] == 0.0


def test_scaling_benchmark_warms_once_without_mutating_config(tmp_path, monkeypatch):
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("speaker_id,path\nA,a.wav\n", encoding="utf-8")
    calls: list[str] = []

    class Pipeline:
        def process(self, path):
            calls.append(path)
            return SimpleNamespace(speakers=[])

    runtime = _runtime(Pipeline(), enrolled=["A"])
    runtime.config = SimpleNamespace(benchmark=SimpleNamespace(warmup_runs=3))

    import sa_app.benchmark.runner as runner_module

    monkeypatch.setattr(
        runner_module,
        "save_benchmark_run",
        lambda report, config, manifest, kind="benchmark", scales=None: None,
    )

    report = runner_module.run_scaling_benchmark(runtime, manifest, scales=[1, 1])

    assert report["model"] == "test_model"
    assert len(report["scales"]) == 2
    assert runtime.config.benchmark.warmup_runs == 3
    assert len(calls) == 5  # 3 config warmups on the first scale, none on the second


def test_scaling_benchmark_rejects_empty_scales(tmp_path):
    import sa_app.benchmark.runner as runner_module

    runtime = _runtime(SimpleNamespace(process=lambda path: SimpleNamespace(speakers=[])))

    with pytest.raises(ValueError, match="non-empty"):
        runner_module.run_scaling_benchmark(runtime, tmp_path / "manifest.csv", scales=[])


def test_run_rows_reports_diagnostics_and_catalog_coverage():
    class Pipeline:
        def __init__(self):
            self.calls = 0

        def process(self, path):
            self.calls += 1
            if path == "a1.wav":
                return SimpleNamespace(
                    speakers=[
                        _speaker_result(
                            identity="A",
                            decision="MATCH",
                            similarity=0.91,
                            candidates=[_candidate("A", 0.91)],
                        )
                    ]
                )
            if path == "a2.wav":
                return SimpleNamespace(
                    speakers=[
                        _speaker_result(
                            identity=None,
                            decision="UNKNOWN",
                            reason="BELOW_THRESHOLD",
                            similarity=0.42,
                            candidates=[_candidate("A", 0.42)],
                        )
                    ]
                )
            if path == "b1.wav":
                return SimpleNamespace(
                    speakers=[
                        _speaker_result(
                            identity="A",
                            decision="MATCH",
                            similarity=0.80,
                            candidates=[_candidate("A", 0.80), _candidate("B", 0.61)],
                        )
                    ]
                )
            return SimpleNamespace(
                speakers=[
                    _speaker_result(
                        identity=None,
                        decision="UNKNOWN",
                        reason="NO_CANDIDATES",
                    )
                ]
            )

    runtime = _runtime(Pipeline(), enrolled=["A"])
    rows = [
        {"speaker_id": "A", "path": "a1.wav", "is_known": "true"},
        {"speaker_id": "A", "path": "a2.wav", "is_known": "true"},
        {"speaker_id": "B", "path": "b1.wav", "is_known": "true"},
        {"speaker_id": "ghost", "path": "u.wav", "is_known": "false"},
    ]

    report = _run_rows(runtime, rows)

    assert report["knownRows"] == 3
    assert report["unknownRows"] == 1
    assert report["top1Accuracy"] == pytest.approx(1 / 3)
    assert report["unknownRejectionRate"] == 1.0
    assert report["decisionReasons"] == {
        "BELOW_THRESHOLD": 1,
        "MATCH": 2,
    }
    assert report["similarityStats"]["mean"] == pytest.approx((0.91 + 0.42 + 0.80) / 3)

    by_speaker = {item["speakerId"]: item for item in report["perSpeaker"]}
    assert by_speaker["A"]["attempts"] == 2
    assert by_speaker["A"]["correct"] == 1
    assert by_speaker["A"]["unknownReturned"] == 1
    assert by_speaker["B"]["attempts"] == 1
    assert by_speaker["B"]["correct"] == 0

    assert report["thresholdBlocked"]["count"] == 1
    assert report["thresholdBlocked"]["avgBestScore"] == pytest.approx(0.42)

    assert len(report["topConfusions"]) == 1
    confusion = report["topConfusions"][0]
    assert confusion["expected"] == "B"
    assert confusion["returned"] == "A"
    assert confusion["count"] == 1

    coverage = report["catalog"]["coverage"]
    assert coverage["expectedCount"] == 2
    assert coverage["enrolledOverlap"] == 1
    assert coverage["missingFromCatalog"] == ["B"]
    assert report["catalog"]["enrolledSpeakers"] == ["A"]
    assert report["failedFiles"] == []
