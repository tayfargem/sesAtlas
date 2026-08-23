from typing import Literal

from speaker_recognition.exceptions import ModelUnavailableError

DevicePreference = Literal["auto", "cpu", "cuda"]


def cuda_is_available() -> bool:
    """Return whether the installed PyTorch runtime can use a CUDA device."""
    try:
        import torch
    except ImportError:
        return False
    return bool(torch.cuda.is_available())


def resolve_device(preference: DevicePreference) -> Literal["cpu", "cuda"]:
    """Resolve ``auto`` and fail clearly for an explicitly unavailable CUDA request."""
    if preference == "auto":
        return "cuda" if cuda_is_available() else "cpu"
    if preference == "cuda" and not cuda_is_available():
        raise ModelUnavailableError(
            "CUDA was selected, but the installed PyTorch runtime cannot use a CUDA GPU. "
            "Install a CUDA-enabled PyTorch build or select 'auto'/'cpu'."
        )
    return preference
