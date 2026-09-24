"""Regression guards for the configuration settings page script.

Protects against the reported failure mode: a missing comma between two
field specs made the Enrollment group render an input with
``data-path="H"``; ``readForm()`` then collected a stray top-level key
(``config["H"] = ""``) and POST /v1/config/save failed with
``extra_forbidden`` at ``loc: ["H"]``, so settings could not be applied.

These tests assert that the ``groups`` literal stays well-formed (every
field spec is an array with a dotted path, no duplicates, no
missing-comma hazard), that every rendered path maps to a real
``ApplicationConfig`` leaf, and that the client-side guards remain in
place.
"""

import re
import types
from typing import Any, Union, get_args, get_origin

from pydantic import BaseModel

from speaker_recognition.config import ApplicationConfig
from speaker_recognition.ui.config import CONFIG_UI_HTML

_SCRIPT = re.compile(r"<script>(.*?)</script>", re.DOTALL)
_GROUPS = re.compile(r"const groups = (\[.*?\]);\nlet config", re.DOTALL)
# A field-spec opener: '[' followed by a quoted dotted path and a comma.
_FIELD_SPEC = re.compile(r"\[('[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)+')(,)")
_DOTTED = re.compile(r"^[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)+$")

_REQUIRED_ENROLLMENT_PATHS = {
    "enrollment.store_reference_audio",
    "enrollment.gsm_use_channel_sides",
    "enrollment.gsm_extract_roles",
    "enrollment.hard_filtering",
    "enrollment.hard_filter_min_seconds",
    "enrollment.hard_filter_tail_seconds",
}


def _script() -> str:
    match = _SCRIPT.search(CONFIG_UI_HTML)
    assert match is not None, "settings HTML must contain an inline script block"
    return match.group(1)


def _groups_literal() -> str:
    match = _GROUPS.search(_script())
    assert match is not None, "settings script must define the groups literal"
    return match.group(1)


def _field_specs() -> list[tuple[int, str]]:
    """Return (offset, path) of every field-spec opener in the literal."""
    return [
        (match.start(), match.group(1).strip("'"))
        for match in _FIELD_SPEC.finditer(_groups_literal())
    ]


def _unwrap_optional(annotation: Any) -> Any:
    origin = get_origin(annotation)
    if origin is Union or origin is types.UnionType:
        args = get_args(annotation)
        non_none = [arg for arg in args if arg is not type(None)]
        if len(non_none) == 1 and len(args) - len(non_none) == 1:
            return non_none[0]
    return annotation


def _value_type_of(annotation: Any) -> Any:
    """For ``dict[str, T]`` annotations return ``T``, otherwise None."""
    origin = get_origin(annotation)
    if origin is dict:
        args = get_args(annotation)
        if len(args) == 2:
            return args[1]
    return None


def _resolves_in(model_type: type, segments: list[str]) -> bool:
    cursor: Any = model_type
    # After descending into a dict[str, Model] field, the next segment is a
    # free-form map key (e.g. "l2" in identification.metric_profiles.l2.*).
    expecting_dict_key = False
    for index, segment in enumerate(segments):
        if expecting_dict_key:
            expecting_dict_key = False
            continue
        field = cursor.model_fields.get(segment)
        if field is None:
            return False
        if index == len(segments) - 1:
            return True
        annotation = _unwrap_optional(field.annotation)
        value_type = _value_type_of(annotation)
        if value_type is not None:
            if not isinstance(value_type, type) or not issubclass(value_type, BaseModel):
                return False
            cursor = value_type
            expecting_dict_key = True
            continue
        if not isinstance(annotation, type) or not issubclass(annotation, BaseModel):
            return False
        cursor = annotation
    return True


def test_field_spec_paths_are_dotted_and_unique() -> None:
    specs = _field_specs()
    assert len(specs) >= 120
    paths = [path for _, path in specs]
    assert all(_DOTTED.fullmatch(path) for path in paths), (
        "every field spec must start with a dotted config path, never a bare key like 'H'"
    )
    assert len(set(paths)) == len(paths), "field specs must be unique"


def test_enrollment_gsm_fields_are_rendered() -> None:
    paths = {path for _, path in _field_specs()}
    assert paths >= _REQUIRED_ENROLLMENT_PATHS, (
        "missing enrollment fields (a missing comma silently drops the following "
        "specs and injects a garbage spec)"
    )


def test_no_missing_comma_before_field_specs() -> None:
    literal = _groups_literal()
    for offset, path in _field_specs():
        preceding = literal[:offset].rstrip()
        assert preceding, path
        assert preceding[-1] in (",", "["), (
            f"field spec {path!r} is not comma-separated from the previous entry "
            "(missing comma before it)"
        )


def test_ui_paths_exist_in_config_model() -> None:
    for offset, path in _field_specs():
        assert _resolves_in(ApplicationConfig, path.split(".")), (
            f"UI field {path!r} (offset {offset}) does not exist in ApplicationConfig"
        )


def test_settings_search_filters_fields_as_you_type() -> None:
    html = CONFIG_UI_HTML
    assert '<input id="search" type="search"' in html
    assert "const term=(document.getElementById('search').value||'').trim().toLowerCase()" in html
    # The match covers label, dotted path and help text, and searching spans
    # every category rather than only the active tab.
    assert "${path} ${label} ${help||''}".replace("${", "${") in html
    assert "searching||categories[activeCategory].includes(group.title)" in html
    assert "searchInput.addEventListener('input',onSearch)" in html
    # An unmatched search explains itself instead of rendering an empty page.
    assert "Eşleşen ayar yok" in html


def test_client_guards_against_garbage_specs() -> None:
    script = _script()
    assert "group.fields.filter(spec=>Array.isArray(spec)" in script, (
        "render() must skip non-array field specs so a malformed literal cannot create stray inputs"
    )
    assert ".test(input.dataset.path" in script and "input.dataset.path||''" in script, (
        "readForm() must only write values for real dotted paths"
    )
