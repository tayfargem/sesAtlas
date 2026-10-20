"""Single-flight behaviour of the native file dialog.

The dialog blocks its threadpool worker until the user closes it, so a second
concurrent request must fail fast (409) instead of queueing another blocked
thread, and the lock must be released once the dialog closes.
"""

from __future__ import annotations

import sys
import types

from fastapi.testclient import TestClient

from sa_app.api import local_path_picker
from sa_app.api.app import create_app
from sa_app.api.local_path_picker import DialogBusyError, select_local_path


def test_second_dialog_request_fails_fast_while_one_is_open():
    import pytest

    assert local_path_picker._dialog_lock.acquire(blocking=False)
    try:
        with pytest.raises(DialogBusyError, match="already open"):
            select_local_path("folder")
    finally:
        local_path_picker._dialog_lock.release()


def test_dialog_lock_is_released_after_the_dialog_closes(monkeypatch, tmp_path):
    chosen = tmp_path / "chosen"
    chosen.mkdir()
    fake_root = types.SimpleNamespace(
        withdraw=lambda: None,
        attributes=lambda *args, **kwargs: None,
        destroy=lambda: None,
    )
    fake_tk = types.ModuleType("tkinter")
    fake_tk.Tk = lambda: fake_root
    fake_filedialog = types.ModuleType("tkinter.filedialog")
    fake_filedialog.askdirectory = lambda **kwargs: str(chosen)
    fake_tk.filedialog = fake_filedialog
    monkeypatch.setitem(sys.modules, "tkinter", fake_tk)
    monkeypatch.setitem(sys.modules, "tkinter.filedialog", fake_filedialog)

    result = select_local_path("folder")

    assert result == chosen.resolve()
    # The lock is free again: a second dialog can open immediately.
    assert local_path_picker._dialog_lock.acquire(blocking=False)
    local_path_picker._dialog_lock.release()


def test_select_path_endpoint_answers_409_while_a_dialog_is_open(demo_config):
    assert local_path_picker._dialog_lock.acquire(blocking=False)
    try:
        with TestClient(create_app(demo_config)) as client:
            response = client.post("/v1/data-sources/select-path", json={"sourceType": "folder"})
        assert response.status_code == 409
        assert "already open" in response.json()["detail"]
    finally:
        local_path_picker._dialog_lock.release()
