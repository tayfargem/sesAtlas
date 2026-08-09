import os
from pathlib import Path

import yaml

from .models import ApplicationConfig


def load_config(path: str | Path | None = None) -> ApplicationConfig:
    config_path = Path(path or os.getenv("SPEAKER_CONFIG", "config/application.yaml"))
    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    return ApplicationConfig.model_validate(raw)
