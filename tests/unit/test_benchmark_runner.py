from types import SimpleNamespace

import pytest

from speaker_recognition.benchmark.runner import _run_rows
from speaker_recognition.exceptions import ModelUnavailableError, NoSpeechDetectedError


def test_expected_processing_errors_are_counted_without_stopping_benchmark():
    class FailingPipeline:
        def process(self, path):
            raise NoSpeechDetectedError(f"No usable speech in {path}")

    runtime = SimpleNamespace(
        pipeline=FailingPipeline(),
        embedder=SimpleNamespace(model_key="test_model"),
    )
    rows = [
        {"speaker_id": "known", "path": "known.wav", "is_known": "true"},
        {"speaker_id": "unknown", "path": "unknown.wav", "is_known": "false"},
    ]

    report = _run_rows(runtime, rows)

    assert report["files"] == 2
    assert report["processingErrors"] == 2
    assert report["processingErrorRate"] == 1.0
    assert report["top1Accuracy"] == 0.0
    assert report["unknownRejectionRate"] == 0.0


def test_systemic_model_errors_are_not_hidden_as_file_errors():
    class UnavailablePipeline:
        def process(self, path):
            raise ModelUnavailableError(f"Model unavailable while processing {path}")

    runtime = SimpleNamespace(
        pipeline=UnavailablePipeline(),
        embedder=SimpleNamespace(model_key="test_model"),
    )

    with pytest.raises(ModelUnavailableError):
        _run_rows(
            runtime,
            [{"speaker_id": "known", "path": "known.wav", "is_known": "true"}],
        )
