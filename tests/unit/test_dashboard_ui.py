"""Regression guards for the benchmark dashboard page script."""

import re

from speaker_recognition.api.dashboard_ui import DASHBOARD_UI_HTML


def _dashboard_script() -> str:
    match = re.search(r"<script>(.*?)</script>", DASHBOARD_UI_HTML, re.DOTALL)
    assert match is not None, "dashboard HTML must contain an inline script block"
    return match.group(1)


def test_benchmark_runner_uses_defined_request_helper() -> None:
    script = _dashboard_script()
    assert "req('/v1/benchmarks/run'" in script
    assert "request(" not in script


def test_undo_and_delete_report_through_run_status_element() -> None:
    script = _dashboard_script()
    assert "$('runStatus')" in script
    assert not re.search(r"(?<![.\w])status\(", script)
