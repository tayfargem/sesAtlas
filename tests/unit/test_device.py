import pytest

from sa_core.exceptions import ModelUnavailableError
from sa_core.utils import device


def test_auto_device_uses_cuda_when_available(monkeypatch):
    monkeypatch.setattr(device, "cuda_is_available", lambda: True)

    assert device.resolve_device("auto") == "cuda"


def test_auto_device_falls_back_to_cpu(monkeypatch):
    monkeypatch.setattr(device, "cuda_is_available", lambda: False)

    assert device.resolve_device("auto") == "cpu"


def test_explicit_unavailable_cuda_is_rejected(monkeypatch):
    monkeypatch.setattr(device, "cuda_is_available", lambda: False)

    with pytest.raises(ModelUnavailableError, match="CUDA-enabled PyTorch"):
        device.resolve_device("cuda")
