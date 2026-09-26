"""Compatibility shim: this package now lives in :mod:`sa_app.api`."""

from sa_app.api import app, create_app

__all__ = ["app", "create_app"]
