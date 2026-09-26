"""Machine-checked import boundaries between the SesAtlas packages.

The engine split is only worth something if the dependency direction is
enforced rather than documented, so this test parses the import graph with
:mod:`ast` and fails on any arrow the plan forbids:

- ``sa_core`` imports no other ``sa_*`` package;
- an engine (``sa_speaker``, ``sa_stt``, ``sa_emotion``, ``sa_tts``) imports no
  other engine;
- no engine imports the host layer, the legacy ``speaker_recognition`` shim, or
  a web/runtime framework;
- ``sa_core`` never imports an engine, the host layer, or the shim either;
- the legacy shim only re-exports, it never defines new behaviour.

Packages that do not exist yet are skipped: the split lands in phases, and this
test becomes stricter as each engine package appears. Once ``sa_tts`` exists the
skips are gone, so a new package cannot be added without a boundary check.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"

CORE = "sa_core"
HOST = "sa_app"
LEGACY_SHIM = "speaker_recognition"
ENGINES = ("sa_speaker", "sa_stt", "sa_emotion", "sa_tts")
WEB_FRAMEWORKS = ("fastapi", "jinja2", "uvicorn", "nicegui", "starlette")

SHIM_MARKER = "compatibility shim"


def _python_files(package: str) -> list[Path]:
    return sorted(path for path in (SRC / package).rglob("*.py") if "__pycache__" not in path.parts)


def _imported_modules(path: Path) -> set[str]:
    """Return every absolute module name imported by `path`.

    Relative imports are resolved against the file's own package so an import
    inside `sa_core` cannot hide behind `from . import x`.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    package_parts = path.relative_to(SRC).parts[:-1]
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package_parts[: len(package_parts) - node.level + 1]
                prefix = ".".join(base)
                modules.add(f"{prefix}.{node.module}" if node.module else prefix)
            elif node.module:
                modules.add(node.module)
    return modules


def _is_shim(path: Path) -> bool:
    docstring = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8"))) or ""
    return SHIM_MARKER in docstring.lower()


def _exists(package: str) -> bool:
    return (SRC / package).is_dir()


@pytest.mark.parametrize("package", (CORE, HOST))
def test_layer_exists_and_is_typed(package: str) -> None:
    assert _python_files(package), f"{package} has no Python modules"
    assert (SRC / package / "py.typed").is_file(), f"{package} must ship a py.typed marker"


@pytest.mark.parametrize("package", ENGINES)
def test_engines_do_not_import_other_engines(package: str) -> None:
    if not _exists(package):
        pytest.skip(f"{package} does not exist yet")
    for path in _python_files(package):
        for module in _imported_modules(path):
            top = module.split(".")[0]
            if top in ENGINES:
                assert top == package, (
                    f"{path.relative_to(SRC)} imports engine {module}; engines must not depend "
                    "on each other"
                )


@pytest.mark.parametrize("package", ENGINES)
def test_engines_do_not_import_host_legacy_shim_or_web_frameworks(package: str) -> None:
    if not _exists(package):
        pytest.skip(f"{package} does not exist yet")
    for path in _python_files(package):
        for module in _imported_modules(path):
            top = module.split(".")[0]
            assert top != HOST, f"{path.relative_to(SRC)} imports the host layer ({module})"
            assert top != LEGACY_SHIM, (
                f"{path.relative_to(SRC)} imports the legacy shim ({module}); an engine "
                "must import its dependencies directly, not through the shim"
            )
            assert top not in WEB_FRAMEWORKS, (
                f"{path.relative_to(SRC)} imports web/runtime framework {module}"
            )


def test_core_does_not_import_engines_host_or_legacy_shim() -> None:
    for path in _python_files(CORE):
        for module in _imported_modules(path):
            top = module.split(".")[0]
            assert top not in ENGINES, f"{path.relative_to(SRC)} imports engine {module}"
            assert top != HOST, f"{path.relative_to(SRC)} imports the host layer ({module})"
            assert top != LEGACY_SHIM, (
                f"{path.relative_to(SRC)} imports the legacy shim ({module}); the core primitives "
                "must be self-contained"
            )


def test_legacy_shim_modules_stay_import_only() -> None:
    """A shim re-exports from the new package; it never gains new behaviour."""
    offenders: list[str] = []
    for path in _python_files(LEGACY_SHIM):
        if not _is_shim(path):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                offenders.append(f"{path.relative_to(SRC)}:{node.lineno} defines {node.name}")
    assert not offenders, "compat shim modules must only re-export: " + "; ".join(offenders)


def test_shim_is_not_under_test_as_an_engine() -> None:
    """Sanity check on the test itself: the shim is never counted as an engine."""
    assert LEGACY_SHIM not in ENGINES
    assert CORE not in ENGINES and HOST not in ENGINES
