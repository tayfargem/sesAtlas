"""Shared immutable-config builder for tests.

Re-exports the production overlay helper under the short name the test suite
uses, so ``updated(ApplicationConfig(), search={"backend": "numpy"})`` reads
the same in every test file.
"""

from sa_app.config.assembly import overlay_config

updated = overlay_config

__all__ = ["updated"]
