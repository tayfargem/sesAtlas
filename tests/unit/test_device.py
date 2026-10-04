import sys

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


def test_cuda_is_available_is_false_when_torch_cannot_be_imported(monkeypatch):
    # A None entry makes `import torch` raise ImportError inside the helper.
    monkeypatch.setitem(sys.modules, "torch", None)

    assert device.cuda_is_available() is False
