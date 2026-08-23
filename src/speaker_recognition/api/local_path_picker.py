"""Native local path selection for the desktop-hosted web UI."""

from pathlib import Path


def select_local_path(source_type: str, current_path: str = "") -> Path | None:
    if source_type not in {"folder", "database"}:
        raise ValueError("sourceType must be 'folder' or 'database'")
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
