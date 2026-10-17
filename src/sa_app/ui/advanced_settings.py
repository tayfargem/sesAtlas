"""Field-level projection of the configuration schema for the advanced admin form.

The advanced settings page edits the very same ``ApplicationConfig`` the loader, the
CLI ``--set`` overrides and the JSON settings endpoints use, so its fields are
derived from the schema instead of a hand-maintained list: a configuration key is
editable in the UI the moment it is declared, and a key cannot go missing from the
page. An annotation this module cannot map raises ``TypeError`` on purpose, so a new
configuration type shows up as a failing test rather than as a field an administrator
cannot reach. A key the form must not offer is named in :data:`NOT_EDITABLE` with the
reason, rather than removed from the schema.

Field labels are the configuration keys themselves, dotted (``search.faiss.nprobe``).
They stay English because ``docs/interface/ui-standard.md`` rule 10 keeps the
machine-facing surface untranslated, and the dotted path is what an administrator
recognises in ``config/*.yaml``, ``.gui-local.json`` and ``--set key=value``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import UnionType
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel
from pydantic.fields import FieldInfo

from sa_app.config.assembly import ApplicationConfig

#: Value casts the form understands. The rendered control follows from the cast, so
#: the template never has to know the configuration schema.
CAST_BOOL = "bool"
CAST_INT = "int"
CAST_FLOAT = "float"
CAST_STR = "str"
CAST_PATH = "path"
CAST_STR_LIST = "list[str]"
CAST_FLOAT_LIST = "list[float]"

KIND_CHECKBOX = "checkbox"
KIND_NUMBER = "number"
KIND_SELECT = "select"
KIND_TEXT = "text"
KIND_LIST = "list"

#: Values an HTML form submits for a ticked checkbox.
_TRUTHY = {"1", "true", "yes", "on"}

#: Keys the schema declares that the form deliberately does not offer.
#:
#: `app.mode` names the pipeline stage a build is supposed to run, but no code path
#: reads it: the workspace, sources, enrolment, analysis, jobs and catalog screens are
#: all served at once, so a mode dropdown would offer a switch that changes nothing. The
#: key stays in the schema because the shipped profiles and every saved
#: `.gui-local.json` set it, and `StrictModel` forbids unknown keys, so removing it
#: would break loading those files rather than silence a dead option.
#:
#: The deprecated ``logging.*`` switches are withheld for the opposite reason: nothing
#: in the application reads them, so offering them as controls would be a dead option.
#: The section stays in the schema so saved configurations keep loading and disappears
#: from them the next time the admin screen writes the file.
NOT_EDITABLE: frozenset[str] = frozenset(
    {
        "app.mode",
        "logging.save_intermediate_results",
        "logging.save_embeddings",
        # Deprecated no-op: enrolment plays references from their original
        # source file instead of copying audio, so the switch would offer a
        # control that changes nothing. It stays in the schema so saved
        # configurations keep loading.
        "enrollment.store_reference_audio",
        # Deprecated no-op: the duplicate scan always scores with
        # `search.metric`, because `duplicate_score_threshold` and
        # `suggestion_score_threshold` are single values rather than per-metric
        # profiles. A dropdown here would offer scores on a scale the thresholds
        # were not tuned for. The key stays in the schema so saved
        # configurations keep loading.
        "speaker_management.dedup_metric",
    }
)


@dataclass(frozen=True, slots=True)
class AdvancedField:
    """One editable configuration value, ready to render and to read back."""

    path: str
    kind: str
    cast: str
    value: str = ""
    options: tuple[str, ...] = ()
    checked: bool = False
    nullable: bool = False
    minimum: float | None = None
    maximum: float | None = None
    step: str = ""
    help: str = ""
    element_id: str = ""

    def __post_init__(self) -> None:
        # A dotted path is not a usable id or label target in HTML.
        if not self.element_id:
            object.__setattr__(self, "element_id", self.path.replace(".", "-"))


@dataclass(frozen=True, slots=True)
class AdvancedGroup:
    """The editable fields of one top-level configuration section."""

    key: str
    fields: tuple[AdvancedField, ...]


def _optional(annotation: Any) -> tuple[Any, bool]:
    """Split ``X | None`` into ``(X, True)``; anything else is ``(X, False)``."""
    origin = get_origin(annotation)
    if origin is not Union and origin is not UnionType:
        return annotation, False
    members = get_args(annotation)
    remaining = [item for item in members if item is not type(None)]
    if len(remaining) == len(members):
        return annotation, False
    return (remaining[0] if len(remaining) == 1 else annotation), True


def _bounds(info: FieldInfo) -> tuple[float | None, float | None]:
    """Read ``ge/gt/le/lt`` off a field as HTML ``min``/``max`` hints.

    Exclusive bounds (``gt``/``lt``) become inclusive hints, which is the closest an
    HTML number input can express. The schema stays the authority, so a value typed
    outside a hint is still rejected by validation.
    """
    minimum: float | None = None
    maximum: float | None = None
    for item in info.metadata:
        for attribute, is_minimum in (("ge", True), ("gt", True), ("le", False), ("lt", False)):
            value = getattr(item, attribute, None)
            if value is None:
                continue
            if is_minimum:
                minimum = value if minimum is None else max(minimum, value)
            else:
                maximum = value if maximum is None else min(maximum, value)
    return minimum, maximum


def _number_text(value: Any) -> str:
    """Render a number so reading it back yields the identical value.

    ``repr`` is the shortest round-tripping form; a shorter format such as ``%g``
    would silently round a large value and change the configuration on a round trip.
    """
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return repr(float(value))


def _select_field(
    path: str,
    choices: tuple[str, ...],
    raw: Any,
    help_text: str,
    nullable: bool,
) -> AdvancedField:
    """Build a dropdown. A nullable field gains an empty option meaning "not set"."""
    options = ("", *choices) if nullable else choices
    return AdvancedField(
        path=path,
        kind=KIND_SELECT,
        cast=CAST_STR,
        value="" if raw is None else str(raw),
        options=options,
        nullable=nullable,
        help=help_text,
    )


def _list_field(
    path: str, args: tuple[Any, ...], raw: Any, help_text: str, nullable: bool
) -> AdvancedField:
    """Build the comma-separated control for a ``list[X]`` or ``tuple[X, ...]`` field."""
    item = args[0] if args else str
    if item in {str, Path}:
        cast = CAST_STR_LIST
    elif item in {int, float}:
        cast = CAST_FLOAT_LIST
    else:
        raise TypeError(f"Unsupported list item type for {path}: {item!r}")
    entries = raw if isinstance(raw, list) else []
    return AdvancedField(
        path=path,
        kind=KIND_LIST,
        cast=cast,
        value=", ".join(str(entry) for entry in entries),
        nullable=nullable,
        help=help_text,
    )


def _scalar_field(
    path: str, annotation: Any, info: FieldInfo, raw: Any, nullable: bool
) -> AdvancedField:
    """Build the control for a leaf field."""
    help_text = info.description or ""
    minimum, maximum = _bounds(info)
    origin = get_origin(annotation)
    if annotation is bool:
        return AdvancedField(
            path=path,
            kind=KIND_CHECKBOX,
            cast=CAST_BOOL,
            checked=bool(raw),
            nullable=nullable,
            help=help_text,
        )
    if origin is Literal:
        members = get_args(annotation)
        if all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in members):
            return AdvancedField(
                path=path,
                kind=KIND_NUMBER,
                cast=CAST_INT if all(isinstance(item, int) for item in members) else CAST_FLOAT,
                value="" if raw is None else _number_text(raw),
                minimum=float(min(members)),
                maximum=float(max(members)),
                step="1",
                nullable=nullable,
                help=help_text,
            )
        return _select_field(path, tuple(str(item) for item in members), raw, help_text, nullable)
    if isinstance(annotation, type) and issubclass(annotation, StrEnum):
        return _select_field(
            path, tuple(str(member.value) for member in annotation), raw, help_text, nullable
        )
    if origin in {list, tuple}:
        return _list_field(path, get_args(annotation), raw, help_text, nullable)
    if annotation is int:
        return AdvancedField(
            path=path,
            kind=KIND_NUMBER,
            cast=CAST_INT,
            value="" if raw is None else str(raw),
            minimum=minimum,
            maximum=maximum,
            step="1",
            nullable=nullable,
            help=help_text,
        )
    if annotation is float:
        return AdvancedField(
            path=path,
            kind=KIND_NUMBER,
            cast=CAST_FLOAT,
            value="" if raw is None else _number_text(raw),
            minimum=minimum,
            maximum=maximum,
            step="any",
            nullable=nullable,
            help=help_text,
        )
    if annotation in {str, Path}:
        return AdvancedField(
            path=path,
            kind=KIND_TEXT,
            cast=CAST_PATH if annotation is Path else CAST_STR,
            value="" if raw is None else str(raw),
            nullable=nullable,
            help=help_text,
        )
    raise TypeError(f"Unsupported configuration type for {path}: {annotation!r}")


def _collect(
    model: type[BaseModel], values: Mapping[str, Any], prefix: str, out: list[AdvancedField]
) -> None:
    """Walk one configuration model, appending an editable field per leaf value."""
    for name, info in model.model_fields.items():
        path = f"{prefix}{name}"
        if path in NOT_EDITABLE:
            continue
        annotation, nullable = _optional(info.annotation)
        raw = values.get(name)
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            _collect(annotation, raw if isinstance(raw, Mapping) else {}, f"{path}.", out)
            continue
        if get_origin(annotation) is dict:
            # Metric profiles: the metrics are data rather than schema, so the keys of
            # the active configuration decide what the form shows.
            profile_model = get_args(annotation)[1]
            for metric, profile in (raw or {}).items():
                _collect(
                    profile_model,
                    profile if isinstance(profile, Mapping) else {},
                    f"{path}.{metric}.",
                    out,
                )
            continue
        out.append(_scalar_field(path, annotation, info, raw, nullable))


def iter_advanced_fields(values: Mapping[str, Any]) -> Iterator[AdvancedField]:
    """Yield every editable configuration field of a dumped configuration."""
    collected: list[AdvancedField] = []
    _collect(ApplicationConfig, values, "", collected)
    return iter(collected)


def advanced_field_groups(values: Mapping[str, Any]) -> list[AdvancedGroup]:
    """Group the editable fields by top-level configuration section.

    `values` is a configuration dumped with ``model_dump(mode="json")``. Taking the
    dump rather than the model lets a rejected submission be re-rendered with the
    values the administrator typed.
    """
    grouped: dict[str, list[AdvancedField]] = {}
    for entry in iter_advanced_fields(values):
        grouped.setdefault(entry.path.split(".", 1)[0], []).append(entry)
    return [AdvancedGroup(key=key, fields=tuple(entries)) for key, entries in grouped.items()]


def _assign(target: dict[str, Any], path: str, value: Any) -> None:
    """Write ``value`` at the dotted ``path`` of a nested mapping, creating levels."""
    keys = path.split(".")
    cursor = target
    for key in keys[:-1]:
        nested = cursor.get(key)
        if not isinstance(nested, dict):
            nested = {}
            cursor[key] = nested
        cursor = nested
    cursor[keys[-1]] = value


def _coerce(entry: AdvancedField, submitted: Any) -> Any:
    """Turn one submitted form value into the value the schema expects."""
    if entry.kind == KIND_CHECKBOX:
        return str(submitted).strip().lower() in _TRUTHY
    text = str(submitted).strip()
    if entry.kind == KIND_NUMBER:
        if not text:
            if entry.nullable:
                return None
            raise ValueError(f"{entry.path} must be a number")
        try:
            return int(text) if entry.cast == CAST_INT else float(text)
        except ValueError as exc:
            raise ValueError(f"{entry.path} must be a number") from exc
    if entry.kind == KIND_SELECT:
        if not text:
            if entry.nullable:
                return None
            raise ValueError(f"{entry.path} must be one of: {', '.join(entry.options)}")
        return text
    if entry.kind == KIND_LIST:
        items = [part.strip() for part in text.split(",") if part.strip()]
        if not items:
            return None if entry.nullable else []
        if entry.cast == CAST_FLOAT_LIST:
            try:
                return [float(item) for item in items]
            except ValueError as exc:
                raise ValueError(f"{entry.path} must be a list of numbers") from exc
        return items
    if not text and entry.nullable:
        return None
    return text


def merge_advanced_form(config: ApplicationConfig, form: Mapping[str, Any]) -> dict[str, Any]:
    """Overlay a submitted advanced form onto the active configuration.

    A browser posts an unticked checkbox as an absent key, so absence is a value
    only for booleans; a missing key for anything else is a control the page did not
    send and is reported as an error rather than silently reset. The result is a raw
    mapping, and the caller validates it, which is what enforces the cross-field
    rules of the schema.
    """
    merged = config.model_dump(mode="json")
    for entry in iter_advanced_fields(merged):
        if entry.kind != KIND_CHECKBOX and entry.path not in form:
            raise ValueError(f"{entry.path} was not submitted")
        _assign(merged, entry.path, _coerce(entry, form.get(entry.path, "")))
    return merged
