"""Compatibility shim: this module now lives in :mod:`sa_app.orchestration.services`."""

from sa_app.orchestration.services import (
    ApplicationServices,
    create_services,
)

__all__ = ["ApplicationServices", "create_services"]
