import sys
import types
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from sa_core.config.models import DiarizationConfig
from sa_core.diarization.sherpa_diarizer import SherpaOnnxDiarizer
from sa_core.types import (
    AudioStream,
    DiarizedSegment,
)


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


def test_silent_gap_between_same_speaker_segments_is_not_bridged(tmp_path):
    diarizer = SherpaOnnxDiarizer(
        DiarizationConfig(overlap_detection=False, expected_speakers=1), tmp_path
    )
    stream = AudioStream("mono", np.zeros(32000, dtype=np.float32), 16000)
    segments = [
        DiarizedSegment(0.0, 1.0, "SPEAKER_00"),
        DiarizedSegment(1.5, 2.5, "SPEAKER_00"),
    ]

    with patch.object(diarizer, "_process", return_value=segments):
        result = diarizer.diarize(stream)

    assert [(item.start_seconds, item.end_seconds) for item in result] == [
        (0.0, 1.0),
        (1.5, 2.5),
    ]


def test_sherpa_model_is_constructed_once_and_reclustered_per_call(tmp_path, monkeypatch):
    class FakeClustering:
        def __init__(self, num_clusters, threshold):
            self.num_clusters = num_clusters
            self.threshold = threshold

    class FakeConfig:
        def __init__(self, **kwargs):
            self.segmentation = kwargs["segmentation"]
            self.embedding = kwargs["embedding"]
            self.clustering = kwargs["clustering"]

        def validate(self):
            return True

    class FakeResult:
        def __init__(self):
            self.clustering = None

        def sort_by_start_time(self):
            return []

    class FakeDiarizer:
        instances = 0

        def __init__(self, config):
            FakeDiarizer.instances += 1
            self.config = config

        def set_config(self, config):
            self.config = config

        def process(self, samples):
            return FakeResult()

    mod = types.ModuleType("sherpa_onnx")
    mod.OfflineSpeakerDiarizationConfig = FakeConfig
    mod.OfflineSpeakerSegmentationModelConfig = lambda **kwargs: object()
    mod.OfflineSpeakerSegmentationPyannoteModelConfig = lambda **kwargs: object()
    mod.SpeakerEmbeddingExtractorConfig = lambda **kwargs: object()
    mod.FastClusteringConfig = FakeClustering
    mod.OfflineSpeakerDiarization = FakeDiarizer
    monkeypatch.setitem(sys.modules, "sherpa_onnx", mod)

    models_dir = tmp_path / "models"
    segmentation = models_dir / "diarization" / "pyannote-segmentation-3.0" / "model.onnx"
    segmentation.parent.mkdir(parents=True)
    segmentation.write_bytes(b"x")
    embedding = models_dir / "diarization" / "3dspeaker-eres2net-base.onnx"
    embedding.write_bytes(b"x")

    config = SimpleNamespace(
        clustering_threshold=0.6,
        expected_speakers=None,
        min_speakers=1,
        max_speakers=4,
        overlap_detection=True,
    )
    diarizer = SherpaOnnxDiarizer(config, models_dir)
    stream = AudioStream("mono", np.zeros(32000, dtype=np.float32), 16000)

    diarizer.diarize(stream)
    diarizer.diarize(stream)

    assert FakeDiarizer.instances == 1


def test_sherpa_config_honors_min_duration_on_and_off(tmp_path, monkeypatch):
    captured_kwargs = {}

    class FakeConfig:
        def __init__(self, **kwargs):
            nonlocal captured_kwargs
            captured_kwargs = kwargs
            self.clustering = kwargs["clustering"]

        def validate(self):
            return True

    class FakeDiarizer:
        def __init__(self, config):
            self.config = config

        def set_config(self, config):
            self.config = config

        def process(self, samples):
            class FakeResult:
                def sort_by_start_time(self):
                    return []

            return FakeResult()

    mod = types.ModuleType("sherpa_onnx")
    mod.OfflineSpeakerDiarizationConfig = FakeConfig
    mod.OfflineSpeakerSegmentationModelConfig = lambda **kwargs: object()
    mod.OfflineSpeakerSegmentationPyannoteModelConfig = lambda **kwargs: object()
    mod.SpeakerEmbeddingExtractorConfig = lambda **kwargs: object()
    mod.FastClusteringConfig = lambda **kwargs: SimpleNamespace(**kwargs)
    mod.OfflineSpeakerDiarization = FakeDiarizer
    monkeypatch.setitem(sys.modules, "sherpa_onnx", mod)

    models_dir = tmp_path / "models"
    segmentation = models_dir / "diarization" / "pyannote-segmentation-3.0" / "model.onnx"
    segmentation.parent.mkdir(parents=True)
    segmentation.write_bytes(b"x")
    embedding = models_dir / "diarization" / "3dspeaker-eres2net-base.onnx"
    embedding.write_bytes(b"x")

    config = DiarizationConfig(
        clustering_threshold=0.45,
        min_duration_on=0.2,
        min_duration_off=0.4,
        expected_speakers=2,
    )
    diarizer = SherpaOnnxDiarizer(config, models_dir)
    stream = AudioStream("mono", np.zeros(16000, dtype=np.float32), 16000)
    diarizer.diarize(stream)
    assert captured_kwargs.get("min_duration_on") == 0.2
    assert captured_kwargs.get("min_duration_off") == 0.4


def test_intersect_diarization_two_pointer_sweep_equivalence():
    from sa_core.diarization.postprocess import intersect_diarization
    from sa_core.types import SpeechSegment

    diarized = [
        DiarizedSegment(0.5, 2.0, "SPEAKER_00"),
        DiarizedSegment(2.5, 4.0, "SPEAKER_01"),
        DiarizedSegment(4.5, 6.0, "SPEAKER_00"),
    ]
    speech = [
        SpeechSegment(0.0, 1.0),
        SpeechSegment(1.5, 3.0),
        SpeechSegment(3.5, 5.0),
    ]

    result = intersect_diarization(diarized, speech)

    expected = [
        DiarizedSegment(0.5, 1.0, "SPEAKER_00"),
        DiarizedSegment(1.5, 2.0, "SPEAKER_00"),
        DiarizedSegment(2.5, 3.0, "SPEAKER_01"),
        DiarizedSegment(3.5, 4.0, "SPEAKER_01"),
        DiarizedSegment(4.5, 5.0, "SPEAKER_00"),
    ]
    assert result == expected
