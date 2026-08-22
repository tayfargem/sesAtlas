import os
from pathlib import Path

import yaml

from .models import ApplicationConfig


def load_config(path: str | Path | None = None) -> ApplicationConfig:
    configured_path: str | Path
    if path is not None:
        configured_path = path
    else:
        configured_path = os.environ.get("SPEAKER_CONFIG", "")
        if not configured_path:
            gui_override = Path("config/application-gui.yaml")
            configured_path = gui_override if gui_override.is_file() else "config/application.yaml"
    config_path = Path(configured_path)
    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    return ApplicationConfig.model_validate(raw)
