"""Compatibility shim: this module now lives in :mod:`sa_app.ui.i18n`."""

from sa_app.ui.i18n import (
    CATALOG,
    DEFAULT_LOCALE,
    LOCALE_COOKIE,
    LOCALE_LABELS,
    LOCALES,
    js_strings,
    normalise_locale,
    resolve_locale,
    translate,
    translator,
)

__all__ = [
    "CATALOG",
    "DEFAULT_LOCALE",
    "LOCALES",
    "LOCALE_COOKIE",
    "LOCALE_LABELS",
    "js_strings",
    "normalise_locale",
    "resolve_locale",
    "translate",
    "translator",
]
