"""Field-level projection of the configuration schema for the admin settings form.

The settings page edits the very same ``ApplicationConfig`` the loader, the CLI
``--set`` overrides and the JSON settings endpoints use, so its fields are derived
from the schema instead of a hand-maintained list: a configuration key is editable
in the UI the moment it is declared, and a key cannot go missing from the page. An
annotation this module cannot map raises ``TypeError`` on purpose, so a new
configuration type shows up as a failing test rather than as a field an administrator
cannot reach.

The page has two tiers over that one derivation, and both are curation lists rather
than a second copy of the schema:

- :data:`PINNED` is the short set an operator changes routinely. It is promoted out of
  its section so it renders open at the top of the page, and it is removed from the
  grouped tier below so no key renders twice. Deriving it instead (by promoting whole
  sections, say) would make "the few settings that matter daily" a side effect of how
  the schema happens to be shaped: ``search`` alone is 28 flat keys.
- :data:`NOT_EDITABLE` is the set the form must *not* offer, each withheld for a stated
  reason. The keys stay in the schema because shipped profiles and saved
  ``.gui-local.json`` files set them and ``StrictModel`` forbids unknown keys, so
  removing them would stop those files loading rather than silence a dead option.

Field labels are the configuration keys themselves, dotted (``search.faiss.nprobe``).
They stay English because ``docs/interface/ui-standard.md`` rule 10 keeps the
machine-facing surface untranslated, and the dotted path is what an administrator
recognises in ``config/*.yaml``, ``.gui-local.json`` and ``--set key=value``. Both
tiers use that one vocabulary: a promoted key is not renamed or given an alias, it is
only moved, so there is a single name per key on the whole page.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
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

#: Keys promoted to the always-open tier at the top of the settings page.
#:
#: Order is the order an administrator reads them: what the machine runs on, then what
#: identifies a voice, then what matches it, then how much work may run at once and
#: which directories it may touch. Each entry is a decision with a consequence worth
#: stating rather than a guess at "most important":
#:
#: - ``app.device`` -- CPU or CUDA, and the one choice that decides whether the rest
#:   of the engine settings are reachable at all.
#: - ``embedding.provider`` / ``embedding.model`` -- which voice model produces the
#:   vectors. Changing the model invalidates the existing catalog, so it belongs where
#:   an administrator sees the rebuild warning rather than three groups down.
#: - ``search.backend`` / ``search.metric`` -- how vectors are indexed and compared.
#:   The metric sets the scale that every threshold in the schema is tuned against, so
#:   it is edited alongside them rather than inside them.
#: - ``api.inference_executor`` -- whether heavy inference runs in the supervised child
#:   process or inside the API worker. A one-line setting that decides process stability.
#: - ``api.max_concurrent_jobs`` / ``api.max_writer_jobs`` / ``api.intra_job_workers``
#:   -- the three limits that decide how much work the host takes on.
#: - ``api.max_upload_bytes`` / ``api.allowed_data_roots`` -- the two limits that decide
#:   what the install will accept and read.
#: - ``api.allow_local_file_dialog`` -- whether the browser may offer a local file
#:   picker, which is the one setting whose effect is visible in the UI itself.
#:
#: Everything not named here stays reachable in its section group; promoting a key is a
#: presentation decision, never the only way to reach it.
PINNED: tuple[str, ...] = (
    "app.device",
    "embedding.provider",
    "embedding.model",
    "search.backend",
    "search.metric",
    "api.inference_executor",
    "api.max_concurrent_jobs",
    "api.max_writer_jobs",
    "api.intra_job_workers",
    "api.max_upload_bytes",
    "api.allow_local_file_dialog",
    "api.allowed_data_roots",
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


@dataclass(frozen=True, slots=True)
class SettingsForm:
    """The whole configuration as one page: a promoted tier, then section groups.

    ``shown`` and ``total`` let the page say "12 of 210" while a filter is active, so
    an administrator can tell a narrow result from an empty one.
    """

    pinned: tuple[AdvancedField, ...]
    groups: tuple[AdvancedGroup, ...]
    withheld: tuple[str, ...]
    needle: str
    shown: int
    total: int

    @property
    def filtering(self) -> bool:
        """Whether a filter is narrowing the page, as opposed to showing all of it."""
        return bool(self.needle)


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
            if isinstance(profile_model, type) and issubclass(profile_model, BaseModel):
                for metric, profile in (raw or {}).items():
                    _collect(
                        profile_model,
                        profile if isinstance(profile, Mapping) else {},
                        f"{path}.{metric}.",
                        out,
                    )
            else:
                for key, val in (raw or {}).items():
                    out.append(_scalar_field(f"{path}.{key}", profile_model, info, val, False))
            continue
        out.append(_scalar_field(path, annotation, info, raw, nullable))


def iter_advanced_fields(values: Mapping[str, Any]) -> Iterator[AdvancedField]:
    """Yield every editable configuration field of a dumped configuration."""
    collected: list[AdvancedField] = []
    _collect(ApplicationConfig, values, "", collected)
    return iter(collected)


def settings_form(values: Mapping[str, Any], *, needle: str = "") -> SettingsForm:
    """Build the whole settings page from a dumped configuration.

    `values` is a configuration dumped with ``model_dump(mode="json")``. Taking the dump
    rather than the model lets a rejected submission be re-rendered with the values the
    administrator typed, which is the whole reason this takes a mapping.

    `needle` filters on the dotted key, case-insensitively, and matches on a substring
    so ``faiss`` finds ``search.faiss.nprobe`` without the operator typing the section.
    A filtered page opens every group it still shows, because an administrator who
    searched for a key wants to land on it rather than on another closed disclosure.
    """
    term = needle.strip().lower()
    fields = list(iter_advanced_fields(values))
    matches = [entry for entry in fields if not term or term in entry.path.lower()]
    by_path = {entry.path: entry for entry in matches}
    # PINNED order, not schema order: the tier reads top to bottom as a checklist.
    promoted = [by_path[path] for path in PINNED if path in by_path]
    grouped: dict[str, list[AdvancedField]] = {}
    for entry in matches:
        if entry.path in PINNED:
            continue
        grouped.setdefault(entry.path.split(".", 1)[0], []).append(entry)
    return SettingsForm(
        pinned=tuple(promoted),
        groups=tuple(
            AdvancedGroup(key=key, fields=tuple(entries)) for key, entries in grouped.items()
        ),
        withheld=tuple(sorted(NOT_EDITABLE)),
        needle=term,
        shown=len(matches),
        total=len(fields),
    )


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


def merge_advanced_form(
    config: ApplicationConfig,
    form: Mapping[str, Any],
    *,
    rendered: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Overlay a submitted advanced form onto the active configuration.

    A browser posts an unticked checkbox as an absent key, so absence is a value
    only for booleans; a missing key for anything else is a control the page did not
    send and is reported as an error rather than silently reset. The result is a raw
    mapping, and the caller validates it, which is what enforces the cross-field
    rules of the schema.

    A filtered page submits only its own controls. ``rendered`` names those controls:
    keys outside it keep their current value, while a rendered-but-absent checkbox
    still means false. Without it the full form keeps the strict all-fields contract.
    """
    merged = config.model_dump(mode="json")
    offered = None if rendered is None else set(rendered)
    for entry in iter_advanced_fields(merged):
        if offered is not None and entry.path not in offered:
            continue
        if entry.kind != KIND_CHECKBOX and entry.path not in form:
            raise ValueError(f"{entry.path} was not submitted")
        _assign(merged, entry.path, _coerce(entry, form.get(entry.path, "")))
    return merged
