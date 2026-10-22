from __future__ import annotations

import sys
from unittest.mock import MagicMock

import numpy as np
import pytest

from sa_core.exceptions import InvalidAudioError, ModelUnavailableError
from sa_speaker.embedding.campplus import CampPlusEmbedder
from sa_speaker.embedding.ecapa import EcapaEmbedder
from sa_speaker.embedding.redimnet2 import RedimNet2Embedder


class _FakeTensor:
    def __init__(self, arr: np.ndarray) -> None:
        self.arr = np.asarray(arr, dtype=np.float32)

    def unsqueeze(self, dim: int) -> _FakeTensor:
        return _FakeTensor(np.expand_dims(self.arr, axis=dim))

    def to(self, device: str) -> _FakeTensor:
        return self

    def detach(self) -> _FakeTensor:
        return self

    def cpu(self) -> _FakeTensor:
        return self

    def numpy(self) -> np.ndarray:
        return self.arr


def test_campplus_embedder_errors_and_methods(tmp_path, monkeypatch):
    with pytest.raises(ModelUnavailableError, match="Unknown campplus model"):
        CampPlusEmbedder(tmp_path, model="invalid_model")

    embedder = CampPlusEmbedder(tmp_path)
    assert embedder.model_key == "campplus_3dspeaker_16k"

    # Missing modelscope
    monkeypatch.setitem(sys.modules, "modelscope", None)
    monkeypatch.setitem(sys.modules, "modelscope.pipelines", None)
    with pytest.raises(ModelUnavailableError, match="ModelScope is unavailable"):
        embedder._load()

    # Missing model dir
    fake_modelscope = MagicMock()
    monkeypatch.setitem(sys.modules, "modelscope", fake_modelscope)
    monkeypatch.setitem(sys.modules, "modelscope.pipelines", fake_modelscope)
    monkeypatch.setitem(sys.modules, "modelscope.utils", fake_modelscope)
    monkeypatch.setitem(sys.modules, "modelscope.utils.constant", fake_modelscope)
    with pytest.raises(ModelUnavailableError, match="weights are missing"):
        embedder._load()

    # Model dir exists, pipeline fails
    embedder.model_dir.mkdir(parents=True)
    monkeypatch.setattr(
        "sa_speaker.embedding.campplus.verify_model_cache", lambda *args, **kwargs: None
    )
    fake_modelscope.pipeline.side_effect = RuntimeError("Failed to build pipeline")
    with pytest.raises(ModelUnavailableError, match="Unable to load CAM++"):
        embedder._load()

    # Successful pipeline mock
    fake_pipe = MagicMock()
    fake_modelscope.pipeline.side_effect = None
    fake_modelscope.pipeline.return_value = fake_pipe

    embedder._pipeline = None
    loaded = embedder._load()
    assert loaded is fake_pipe
    assert embedder._load() is fake_pipe  # Cached

    # embed validation
    with pytest.raises(ValueError, match="16 kHz"):
        embedder.embed(np.zeros(16000), 8000)

    with pytest.raises(InvalidAudioError, match="too short"):
        embedder.embed(np.zeros(200), 16000)

    # embed success
    monkeypatch.setattr(
        embedder, "_infer_chunk", lambda inf, chunk: np.ones((len(chunk), 192), dtype=np.float32)
    )
    vec = embedder.embed(np.zeros(16000), 16000)
    assert vec.shape == (192,)

    # embed_batch validation and execution
    empty = embedder.embed_batch([], 16000)
    assert empty.shape == (0, 192)

    with pytest.raises(ValueError, match="16 kHz"):
        embedder.embed_batch([np.zeros(16000)], 8000)

    with pytest.raises(InvalidAudioError, match="too short"):
        embedder.embed_batch([np.zeros(200)], 16000)

    batch_vecs = embedder.embed_batch([np.zeros(16000), np.zeros(20000)], 16000)
    assert batch_vecs.shape == (2, 192)


def test_redimnet2_embedder_errors_and_methods(tmp_path, monkeypatch):
    embedder = RedimNet2Embedder(tmp_path, model="b2")
    assert embedder.model_key == "redimnet2_b2"

    # Missing torch
    monkeypatch.setitem(sys.modules, "torch", None)
    with pytest.raises(ModelUnavailableError, match="PyTorch is unavailable"):
        embedder._load()

    # Missing hubconf.py
    fake_torch = MagicMock()
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setattr(
        "sa_speaker.embedding.redimnet2.verify_model_cache", lambda *args, **kwargs: None
    )
    with pytest.raises(ModelUnavailableError, match="repository is missing"):
        embedder._load()

    # hubconf.py exists, load fails
    repo_dir = tmp_path / "redimnet2" / "repository"
    repo_dir.mkdir(parents=True)
    (repo_dir / "hubconf.py").write_text("# hubconf\n", encoding="utf-8")
    fake_torch.hub.load.side_effect = RuntimeError("Corrupt weights")
    with pytest.raises(ModelUnavailableError, match="Unable to load ReDimNet2"):
        embedder._load()

    # Load success
    mock_model = MagicMock()
    mock_model.to.return_value = mock_model
    mock_model.eval.return_value = mock_model
    fake_torch.hub.load.side_effect = None
    fake_torch.hub.load.return_value = mock_model

    embedder._model = None
    assert embedder._load() is mock_model
    assert embedder._load() is mock_model

    # embed validation
    with pytest.raises(ValueError, match="16 kHz"):
        embedder.embed(np.zeros(16000), 8000)

    with pytest.raises(InvalidAudioError, match="too short"):
        embedder.embed(np.zeros(200), 16000)

    # embed execution
    fake_torch.from_numpy.side_effect = lambda arr: _FakeTensor(arr)
    mock_model.side_effect = lambda t: _FakeTensor(np.ones((t.arr.shape[0], 192), dtype=np.float32))
    vec = embedder.embed(np.zeros(16000), 16000)
    assert vec.shape == (192,)

    # embed_batch validation and execution
    empty = embedder.embed_batch([], 16000)
    assert empty.shape == (0, 192)

    with pytest.raises(ValueError, match="16 kHz"):
        embedder.embed_batch([np.zeros(16000)], 8000)

    with pytest.raises(InvalidAudioError, match="too short"):
        embedder.embed_batch([np.zeros(200)], 16000)

    # Same length and different lengths
    batch_vecs = embedder.embed_batch([np.zeros(16000), np.zeros(16000)], 16000)
    assert batch_vecs.shape == (2, 192)

    diff_vecs = embedder.embed_batch([np.zeros(16000), np.zeros(20000)], 16000)
    assert diff_vecs.shape == (2, 192)


def test_ecapa_embedder_errors_and_methods(tmp_path, monkeypatch):
    with pytest.raises(ModelUnavailableError, match="Unknown ecapa model"):
        EcapaEmbedder(tmp_path, model="invalid_model")

    embedder = EcapaEmbedder(tmp_path)
    assert embedder.model_key == "ecapa_speechbrain_voxceleb"

    # Missing speechbrain
    monkeypatch.setitem(sys.modules, "speechbrain", None)
    monkeypatch.setitem(sys.modules, "speechbrain.inference.classifiers", None)
    with pytest.raises(ModelUnavailableError, match="SpeechBrain is unavailable"):
        embedder._load()

    # Missing hyperparams.yaml
    fake_sb = MagicMock()
    monkeypatch.setitem(sys.modules, "speechbrain", fake_sb)
    monkeypatch.setitem(sys.modules, "speechbrain.inference.classifiers", fake_sb)
    monkeypatch.setitem(sys.modules, "speechbrain.utils.fetching", fake_sb)
    monkeypatch.setattr(
        "sa_speaker.embedding.ecapa.verify_model_cache", lambda *args, **kwargs: None
    )
    with pytest.raises(ModelUnavailableError, match="weights are missing"):
        embedder._load()

    # hyperparams.yaml exists, Classifier fails
    embedder.savedir.mkdir(parents=True)
    (embedder.savedir / "hyperparams.yaml").write_text("# hyperparams\n", encoding="utf-8")
    fake_sb.EncoderClassifier.from_hparams.side_effect = RuntimeError("Failed to load")
    with pytest.raises(ModelUnavailableError, match="Unable to load ECAPA"):
        embedder._load()

    # Load success
    mock_classifier = MagicMock()
    fake_sb.EncoderClassifier.from_hparams.side_effect = None
    fake_sb.EncoderClassifier.from_hparams.return_value = mock_classifier

    embedder._classifier = None
    assert embedder._load() is mock_classifier
    assert embedder._load() is mock_classifier

    # embed validation
    with pytest.raises(ValueError, match="16 kHz"):
        embedder.embed(np.zeros(16000), 8000)

    with pytest.raises(InvalidAudioError, match="too short"):
        embedder.embed(np.zeros(200), 16000)

    # embed execution
    fake_torch = MagicMock()
    fake_torch.from_numpy.side_effect = lambda arr: _FakeTensor(arr)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    mock_classifier.encode_batch.side_effect = lambda t: _FakeTensor(
        np.ones((t.arr.shape[0], 192), dtype=np.float32)
    )
    vec = embedder.embed(np.zeros(16000), 16000)
    assert vec.shape == (192,)

    # embed_batch validation and execution
    empty = embedder.embed_batch([], 16000)
    assert empty.shape == (0, 192)

    with pytest.raises(ValueError, match="16 kHz"):
        embedder.embed_batch([np.zeros(16000)], 8000)

    with pytest.raises(InvalidAudioError, match="too short"):
        embedder.embed_batch([np.zeros(200)], 16000)

    # Batch execution with same and variable lengths
    batch_vecs = embedder.embed_batch([np.zeros(16000), np.zeros(16000)], 16000)
    assert batch_vecs.shape == (2, 192)

    diff_vecs = embedder.embed_batch([np.zeros(16000), np.zeros(20000)], 16000)
    assert diff_vecs.shape == (2, 192)
