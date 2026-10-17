import json
import os
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from .models import ApplicationConfig

_ENVIRONMENT_VALUE = re.compile(r"\$\{([A-Z][A-Z0-9_]*)(?::-([^}]*))?\}")

_GUI_STATE_PATH = Path(".gui-local.json")
_DEFAULT_CONFIG = Path("config/base.yaml")


def _install_root() -> Path:
    """The checkout root when the package runs from a source tree.

    ``src/sa_app/config/loader.py`` sits three levels under the repository root.
    In an installed wheel that path is a ``site-packages`` ancestor with no
    ``config/`` directory, so the fallback below simply does not apply and the
    CWD-relative default is used unchanged.
    """
    return Path(__file__).resolve().parents[3]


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


def _parse_value(text: str) -> Any:
    """Parse a CLI string into typed value; comma-separated sugar becomes list."""
    if text == "":
        return ""
    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError:
        return text
    # Comma-separated list sugar: "a,b,c" -> ["a","b","c"]; keep YAML lists "[a, b]" as-is.
    if isinstance(loaded, str) and "," in loaded:
        parts = [part.strip() for part in loaded.split(",") if part.strip() != ""]
        parsed: list[Any] = []
        for part in parts:
            try:
                value = yaml.safe_load(part)
                parsed.append(value if value is not None else part)
            except yaml.YAMLError:
                parsed.append(part)
        return parsed
    return loaded


def _set_dotted(raw: dict[str, Any], dotted: str, value: Any) -> None:
    keys = dotted.split(".")
    if not dotted or any(not key for key in keys):
        raise ValueError(f"Invalid override key: {dotted!r}")
    cursor: dict[str, Any] = raw
    for key in keys[:-1]:
        existing = cursor.get(key)
        if existing is None:
            cursor[key] = {}
            cursor = cursor[key]
        elif isinstance(existing, dict):
            cursor = existing
        else:
            raise ValueError(f"Cannot set {dotted!r}: intermediate {key!r} is not a mapping")
    cursor[keys[-1]] = value


_LIST_KEYS = {"benchmark.models", "enrollment.gsm_extract_roles", "api.allowed_data_roots"}


def _apply_overrides(raw: dict[str, Any], overrides: list[str] | None) -> dict[str, Any]:
    if not overrides:
        return raw
    result = deepcopy(raw)
    for item in overrides:
        if not isinstance(item, str) or "=" not in item:
            raise ValueError(f"Override must be key=value, got {item!r}")
        key, value_text = item.split("=", 1)
        key = key.strip()
        value_text = value_text.strip()
        if not key:
            raise ValueError(f"Override must be key=value, got {item!r}")
        value = _parse_value(value_text)
        if key in _LIST_KEYS and isinstance(value, str):
            value = [value]
        _set_dotted(result, key, value)
    return result


def _load_mapping(path: Path, chain: tuple[Path, ...] = ()) -> dict[str, Any]:
    resolved = path.resolve()
    if resolved in chain:
        cycle = " -> ".join(str(item) for item in (*chain, resolved))
        raise ValueError(f"Circular configuration inheritance: {cycle}")
    if resolved.suffix.lower() == ".json":
        with resolved.open("r", encoding="utf-8") as handle:
            raw = json.load(handle) or {}
    else:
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


def _resolve_default_config() -> Path:
    configured = os.environ.get("SPEAKER_CONFIG", "")
    if configured:
        return Path(configured)
    if _GUI_STATE_PATH.is_file():
        return _GUI_STATE_PATH
    # Prefer the CWD-relative default (a local override), then fall back to the
    # one shipped with a source checkout so ``uvicorn`` works from any directory.
    if not _DEFAULT_CONFIG.is_file():
        packaged = _install_root() / _DEFAULT_CONFIG
        if packaged.is_file():
            return packaged
    return _DEFAULT_CONFIG


def load_config(
    path: str | Path | None = None, overrides: list[str] | None = None
) -> ApplicationConfig:
    configured_path: str | Path = path if path is not None else _resolve_default_config()
    config_path = Path(configured_path)
    raw = _expand_environment(_load_mapping(config_path))
    raw = _apply_overrides(raw, overrides)
    return ApplicationConfig.model_validate(raw)


def save_local_config(config: ApplicationConfig) -> Path:
    """Write the configuration to the local GUI state file and return its path.

    This is the file :func:`load_config` prefers on the next start, so saving from
    the admin screen is what makes a change survive a restart. The content goes to a
    temporary file first and is renamed into place: an interrupted write must not
    leave a truncated file that the next start would refuse to load.
    """
    destination = _GUI_STATE_PATH
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".json.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(config.model_dump(mode="json"), handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        temporary.replace(destination)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
    return destination
