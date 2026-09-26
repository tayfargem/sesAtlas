"""Compatibility shim: this module now lives in :mod:`sa_core.utils.device`."""

from sa_core.utils.device import (
    DevicePreference,
    Literal,
    ModelUnavailableError,
    cuda_is_available,
    resolve_device,
)

__all__ = [
    "DevicePreference",
    "Literal",
    "ModelUnavailableError",
    "cuda_is_available",
    "resolve_device",
]
