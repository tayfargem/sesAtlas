"""Native local path selection for the desktop-hosted web UI."""

import threading
from pathlib import Path

# One native dialog at a time: the picker blocks its threadpool worker until
# the user closes the dialog, so concurrent calls would starve the sync
# endpoint pool (and Tk itself is not safe to drive from several threads).
# A second request while a dialog is open fails fast instead of queueing.
_dialog_lock = threading.Lock()


class DialogBusyError(RuntimeError):
    """Raised when a native file dialog is already open in this process."""


def select_local_path(source_type: str, current_path: str = "") -> Path | None:
    if source_type not in {"folder", "database"}:
        raise ValueError("sourceType must be 'folder' or 'database'")
    if not _dialog_lock.acquire(blocking=False):
        raise DialogBusyError("A file dialog is already open; close it before requesting another")
    try:
        return _select_with_dialog(source_type, current_path)
    finally:
        _dialog_lock.release()


def _select_with_dialog(source_type: str, current_path: str) -> Path | None:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError as exc:  # pragma: no cover - depends on the Python distribution
        raise RuntimeError("Native file selection requires Tk support") from exc

    initial = Path(current_path).expanduser() if current_path.strip() else None
    if initial is not None and initial.is_file():
        initial = initial.parent
    initial_directory = str(initial) if initial is not None and initial.is_dir() else None
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
        if source_type == "folder":
            selected = filedialog.askdirectory(
                parent=root,
                title="Ses klasörünü seçin",
                initialdir=initial_directory,
                mustexist=True,
            )
        else:
            selected = filedialog.askopenfilename(
                parent=root,
                title="SQLite veritabanını seçin",
                initialdir=initial_directory,
                filetypes=[
                    ("SQLite veritabanı", "*.db *.sqlite *.sqlite3"),
                    ("Tüm dosyalar", "*"),
                ],
            )
    finally:
        root.destroy()
    return Path(selected).resolve() if selected else None
