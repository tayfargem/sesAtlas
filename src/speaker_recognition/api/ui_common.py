# ruff: noqa: E501
"""Shared HTML shell helpers for inline *_ui.py pages (keeps strings DRY)."""

COMMON_HEAD = (
    '<meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    '<link rel="stylesheet" href="/ui/theme.css">'
    '<script defer src="/ui/theme.js"></script>'
)
