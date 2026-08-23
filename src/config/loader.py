import os
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from .models import ApplicationConfig

_ENVIRONMENT_VALUE = re.compile(r"\$\{([A-Z][A-Z0-9_]*)(?::-([^}]*))?\}")


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def _expand_environment(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _expand_environment(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_expand_environment(item) for item in value]
    if not isinstance(value, str):
        return value

    def replace(match: re.Match[str]) -> str:
        name, default = match.groups()
        configured = os.environ.get(name, default)
        if configured is None:
            raise ValueError(f"Configuration environment variable is required: {name}")
        return configured

    return _ENVIRONMENT_VALUE.sub(replace, value)


def _load_mapping(path: Path, chain: tuple[Path, ...] = ()) -> dict[str, Any]:
    resolved = path.resolve()
    if resolved in chain:
        cycle = " -> ".join(str(item) for item in (*chain, resolved))
        raise ValueError(f"Circular configuration inheritance: {cycle}")
    with resolved.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"Configuration root must be a mapping: {resolved}")
    parent = raw.pop("extends", None)
    if parent is None:
        return raw
    parents = [parent] if isinstance(parent, str) else parent
    if not isinstance(parents, list) or not all(isinstance(item, str) for item in parents):
        raise ValueError(f"extends must be a path or list of paths: {resolved}")
    merged: dict[str, Any] = {}
    for parent_path in parents:
        merged = _deep_merge(
            merged,
            _load_mapping(resolved.parent / parent_path, (*chain, resolved)),
        )
    return _deep_merge(merged, raw)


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
    raw = _expand_environment(_load_mapping(config_path))
    return ApplicationConfig.model_validate(raw)
