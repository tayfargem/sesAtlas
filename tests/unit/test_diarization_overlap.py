from unittest.mock import patch

import numpy as np

from speaker_recognition.config.models import DiarizationConfig
from speaker_recognition.diarization.sherpa_diarizer import SherpaOnnxDiarizer
from speaker_recognition.domain.models import AudioStream, DiarizedSegment


def test_overlap_is_resolved_when_disabled(tmp_path):
    diarizer = SherpaOnnxDiarizer(
        DiarizationConfig(overlap_detection=False, expected_speakers=2), tmp_path
    )
    stream = AudioStream("mono", np.zeros(32000, dtype=np.float32), 16000)
    segments = [
        DiarizedSegment(0.0, 1.2, "SPEAKER_00"),
        DiarizedSegment(0.8, 1.8, "SPEAKER_01"),
    ]
    with patch.object(diarizer, "_process", return_value=segments):
        result = diarizer.diarize(stream)

    assert [(item.start_seconds, item.end_seconds) for item in result] == [
        (0.0, 1.2),
        (1.2, 1.8),
    ]


def test_overlap_is_preserved_when_enabled(tmp_path):
    diarizer = SherpaOnnxDiarizer(
        DiarizationConfig(overlap_detection=True, expected_speakers=2), tmp_path
    )
    stream = AudioStream("mono", np.zeros(32000, dtype=np.float32), 16000)
    segments = [
        DiarizedSegment(0.0, 1.2, "SPEAKER_00"),
        DiarizedSegment(0.8, 1.8, "SPEAKER_01"),
    ]
    with patch.object(diarizer, "_process", return_value=segments):
        assert diarizer.diarize(stream) == segments
