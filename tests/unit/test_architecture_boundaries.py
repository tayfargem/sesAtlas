"""Machine-checked import boundaries between the SesAtlas packages.

The engine split is only worth something if the dependency direction is
enforced rather than documented, so this test parses the import graph with
:mod:`ast` and fails on any arrow the plan forbids:

- ``sa_core`` imports no other ``sa_*`` package;
- an engine (``sa_speaker``, ``sa_stt``, ``sa_emotion``, ``sa_tts``) imports no
  other engine;
- no engine imports the host layer or a web/runtime framework;
- ``sa_core`` never imports an engine or the host layer either;
- no package imports ``speaker_recognition``. The compatibility package that
  carried the pre-split import paths during the migration is gone, so a
  reference to it is always a mistake.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"

CORE = "sa_core"
HOST = "sa_app"
RETIRED_SHIM = "speaker_recognition"
ENGINES = ("sa_speaker", "sa_stt", "sa_emotion", "sa_tts")
WEB_FRAMEWORKS = ("fastapi", "jinja2", "uvicorn", "nicegui", "starlette")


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


@pytest.mark.parametrize("package", (CORE, HOST))
def test_layer_exists_and_is_typed(package: str) -> None:
    assert _python_files(package), f"{package} has no Python modules"
    assert (SRC / package / "py.typed").is_file(), f"{package} must ship a py.typed marker"


@pytest.mark.parametrize("package", ENGINES)
def test_engines_do_not_import_other_engines(package: str) -> None:
    for path in _python_files(package):
        for module in _imported_modules(path):
            top = module.split(".")[0]
            if top in ENGINES:
                assert top == package, (
                    f"{path.relative_to(SRC)} imports engine {module}; engines must not depend "
                    "on each other"
                )


@pytest.mark.parametrize("package", ENGINES)
def test_engines_do_not_import_host_or_web_frameworks(package: str) -> None:
    for path in _python_files(package):
        for module in _imported_modules(path):
            top = module.split(".")[0]
            assert top != HOST, f"{path.relative_to(SRC)} imports the host layer ({module})"
            assert top != RETIRED_SHIM, (
                f"{path.relative_to(SRC)} imports the retired compatibility package "
                f"({module}); an engine must import its dependencies directly"
            )
            assert top not in WEB_FRAMEWORKS, (
                f"{path.relative_to(SRC)} imports web/runtime framework {module}"
            )


def test_core_does_not_import_engines_or_host() -> None:
    for path in _python_files(CORE):
        for module in _imported_modules(path):
            top = module.split(".")[0]
            assert top not in ENGINES, f"{path.relative_to(SRC)} imports engine {module}"
            assert top != HOST, f"{path.relative_to(SRC)} imports the host layer ({module})"
            assert top != RETIRED_SHIM, (
                f"{path.relative_to(SRC)} imports the retired compatibility package "
                f"({module}); the core primitives must be self-contained"
            )


def test_compatibility_package_is_gone() -> None:
    """The migration shim is deleted, so no source path may mention it.

    A directory holding only gitignored ``__pycache__`` leftovers is not the
    shim: git cannot remove state it never tracked, so source files — not the
    directory — decide.
    """
    leftover = _python_files(RETIRED_SHIM)
    assert not leftover, (
        f"{RETIRED_SHIM} is an import-only migration shim and must stay deleted; "
        f"found {sorted(path.relative_to(SRC) for path in leftover)}"
    )


def test_only_the_six_declared_packages_exist() -> None:
    """A new top-level package must be declared here and gain a boundary check.

    A top-level directory with no Python source (e.g. stale ``__pycache__``
    of a package deleted years ago) is not a package and must not count.
    """
    found = {
        path.name
        for path in SRC.iterdir()
        if path.is_dir() and not path.name.startswith(".") and _python_files(path.name)
    }
    assert found == {CORE, HOST, *ENGINES}, (
        f"unexpected top-level package(s): {sorted(found - {CORE, HOST, *ENGINES})}"
    )
