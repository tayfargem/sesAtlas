from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from sa_core.config.models import DiarizationConfig
from sa_core.diarization import (
    create_diarizer,
)
from sa_core.diarization.nemo_diarizer import NemoDiarizer
from sa_core.diarization.pyannote_diarizer import PyAnnoteDiarizer
from sa_core.exceptions import DiarizationError, ModelUnavailableError
from sa_core.types import AudioStream


def test_factories_select_new_providers_without_loading(tmp_path):
    pyannote_diarizer = create_diarizer(
        DiarizationConfig(enabled=True, provider="pyannote"), tmp_path
    )
    assert isinstance(pyannote_diarizer, PyAnnoteDiarizer)
    assert pyannote_diarizer._pipeline is None

    nemo_diarizer = create_diarizer(DiarizationConfig(enabled=True, provider="nemo"), tmp_path)
    assert isinstance(nemo_diarizer, NemoDiarizer)
    assert nemo_diarizer._model is None


def test_pyannote_unavailable_error_when_import_fails(tmp_path):
    diarizer = PyAnnoteDiarizer(DiarizationConfig(provider="pyannote"), tmp_path)
    with patch.dict("sys.modules", {"pyannote.audio": None}):
        with pytest.raises(ModelUnavailableError) as exc_info:
            diarizer.warm_up()
        assert "pyannote.audio diarization is selected but unavailable" in str(exc_info.value)


def test_nemo_unavailable_error_when_import_fails(tmp_path):
    diarizer = NemoDiarizer(DiarizationConfig(provider="nemo"), tmp_path)
    with patch.dict("sys.modules", {"nemo.collections.asr": None}):
        with pytest.raises(ModelUnavailableError) as exc_info:
            diarizer.warm_up()
        assert "NVIDIA NeMo diarization is selected but unavailable" in str(exc_info.value)


def test_pyannote_diarize_with_mocked_pipeline(tmp_path):
    config = DiarizationConfig(
        provider="pyannote",
        expected_speakers=2,
        overlap_detection=False,
        min_cluster_duration=0.2,
    )
    diarizer = PyAnnoteDiarizer(config, tmp_path)

    # Mock Annotation tracks
    class MockTurn:
        def __init__(self, start, end):
            self.start = start
            self.end = end

    class MockAnnotation:
        def itertracks(self, yield_label=True):
            return [
                (MockTurn(0.0, 1.2), None, "SPEAKER_A"),
                (MockTurn(0.8, 2.0), None, "SPEAKER_B"),
                (MockTurn(2.2, 2.25), None, "SPEAKER_C"),  # under 0.2s isolated, will be pruned
            ]

    mock_pipeline = MagicMock(return_value=MockAnnotation())
    diarizer._pipeline = mock_pipeline

    stream = AudioStream("test", np.zeros(32000, dtype=np.float32), 16000)
    segments = diarizer.diarize(stream)

    # Overlap was resolved (SPEAKER_00: 0.0-1.2, SPEAKER_01: 1.2-2.0)
    # and tiny SPEAKER_C cluster was reassigned to dominant SPEAKER_00
    assert [(s.start_seconds, s.end_seconds, s.speaker_label) for s in segments] == [
        (0.0, 1.2, "SPEAKER_00"),
        (1.2, 2.0, "SPEAKER_01"),
        (2.2, 2.25, "SPEAKER_00"),
    ]
    mock_pipeline.assert_called_once()
    _, kwargs = mock_pipeline.call_args
    assert kwargs.get("num_speakers") == 2


def test_pyannote_preserves_overlaps_when_enabled(tmp_path):
    config = DiarizationConfig(
        provider="pyannote",
        overlap_detection=True,
        min_cluster_duration=0.1,
    )
    diarizer = PyAnnoteDiarizer(config, tmp_path)

    class MockTurn:
        def __init__(self, start, end):
            self.start = start
            self.end = end

    class MockAnnotation:
        def itertracks(self, yield_label=True):
            return [
                (MockTurn(0.0, 1.2), None, "spk1"),
                (MockTurn(0.8, 2.0), None, "spk2"),
            ]

    diarizer._pipeline = MagicMock(return_value=MockAnnotation())

    stream = AudioStream("test", np.zeros(32000, dtype=np.float32), 16000)
    segments = diarizer.diarize(stream)

    assert [(s.start_seconds, s.end_seconds) for s in segments] == [
        (0.0, 1.2),
        (0.8, 2.0),
    ]


def test_nemo_diarize_with_mocked_model(tmp_path):
    config = DiarizationConfig(
        provider="nemo",
        expected_speakers=2,
        overlap_detection=False,
        min_cluster_duration=0.2,
    )
    diarizer = NemoDiarizer(config, tmp_path)

    mock_model = MagicMock()
    mock_model.diarize.return_value = [
        (0.0, 1.2, "speaker_1"),
        (0.8, 2.0, "speaker_2"),
    ]
    diarizer._model = mock_model

    stream = AudioStream("test", np.zeros(32000, dtype=np.float32), 16000)
    segments = diarizer.diarize(stream)

    assert [(s.start_seconds, s.end_seconds, s.speaker_label) for s in segments] == [
        (0.0, 1.2, "SPEAKER_00"),
        (1.2, 2.0, "SPEAKER_01"),
    ]
    mock_model.diarize.assert_called_once()


def test_pyannote_raises_diarization_error_on_failure(tmp_path):
    config = DiarizationConfig(provider="pyannote")
    diarizer = PyAnnoteDiarizer(config, tmp_path)
    diarizer._pipeline = MagicMock(side_effect=RuntimeError("pipeline exploded"))

    stream = AudioStream("test", np.zeros(16000, dtype=np.float32), 16000)
    with pytest.raises(DiarizationError) as exc_info:
        diarizer.diarize(stream)
    assert "pyannote diarization failed" in str(exc_info.value)


def test_nemo_raises_diarization_error_on_failure(tmp_path):
    config = DiarizationConfig(provider="nemo")
    diarizer = NemoDiarizer(config, tmp_path)
    mock_model = MagicMock()
    mock_model.diarize.side_effect = RuntimeError("nemo exploded")
    diarizer._model = mock_model

    stream = AudioStream("test", np.zeros(16000, dtype=np.float32), 16000)
    with pytest.raises(DiarizationError) as exc_info:
        diarizer.diarize(stream)
    assert "NVIDIA NeMo diarization failed" in str(exc_info.value)
