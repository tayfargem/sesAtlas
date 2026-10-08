import subprocess

import pytest

from sa_app.versions import ALGORITHM_VERSIONS, module_version
from scripts import bump_version
from scripts.bump_version import (
    MAJOR_APPROVAL_ENV,
    VALID_TYPES,
    Version,
    VersioningError,
    ensure_major_approved,
    package_version,
    project_version,
    replace_package_version,
    replace_project_version,
    validate_commit_type,
)


def _pyproject(version: str) -> str:
    return f'[project]\nname = "sesatlas"\nversion = "{version}"\n'


def _package(version: str) -> str:
    return f'__version__ = "{version}"\n'


def _stage(monkeypatch, files: str, project: str | None, package: str | None, head: str | None):
    """Point the staged-version check at a fake git index and HEAD."""
    monkeypatch.setattr(
        bump_version,
        "_git",
        lambda *args, capture_output=False: subprocess.CompletedProcess(
            list(args), 0, stdout=files
        ),
    )
    blobs = {
        bump_version.INDEX_PROJECT_REF: project,
        bump_version.INDEX_PACKAGE_REF: package,
        bump_version.HEAD_PROJECT_REF: head,
    }
    monkeypatch.setattr(bump_version, "_git_content", lambda revision: blobs.get(revision))


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        ("major", "2.0.0"),
        ("minor", "1.3.0"),
        ("patch", "1.2.4"),
    ],
)
def test_semantic_version_bump_resets_lower_components(level, expected):
    assert str(Version.parse("1.2.3").bump(level)) == expected


@pytest.mark.parametrize("value", ["v1.2.3", "1.2", "1.2.3-beta", "01.2.3"])
def test_version_requires_exact_major_minor_patch(value):
    with pytest.raises(VersioningError, match="MAJOR.MINOR.PATCH"):
        Version.parse(value)


def test_project_version_only_reads_project_section():
    content = """
[build-system]
version = "9.9.9"

[project]
name = "sesatlas"
version = "1.2.3"

[tool.example]
version = "8.8.8"
"""

    assert project_version(content) == Version(1, 2, 3)


def test_replace_project_version_preserves_other_version_fields():
    content = """
[project]
name = "sesatlas"
version = "1.2.3"

[tool.example]
version = "8.8.8"
"""

    updated = replace_project_version(content, Version(2, 0, 0))

    assert 'version = "2.0.0"' in updated
    assert 'version = "8.8.8"' in updated


def test_package_version_helpers_keep_runtime_metadata_in_sync():
    content = '"""Package."""\n\n__version__ = "1.2.3"\n'

    updated = replace_package_version(content, Version(1, 3, 0))

    assert package_version(updated) == Version(1, 3, 0)
    assert '__version__ = "1.3.0"' in updated


def test_automated_commit_types_are_exact_and_semver_compatible():
    assert VALID_TYPES == ("fix", "feat", "release", "docs", "test", "maint")
    for commit_type in ("fix", "docs", "test", "maint"):
        validate_commit_type("patch", commit_type)
    validate_commit_type("minor", "feat")
    validate_commit_type("major", "release")

    with pytest.raises(VersioningError, match="minor bump"):
        validate_commit_type("minor", "fix")
    with pytest.raises(VersioningError, match="Unsupported commit type"):
        validate_commit_type("patch", "chore")


def test_module_version_keeps_major_zero():
    assert module_version(0) == "0.0.0"
    assert module_version(1) == "0.1.0"
    assert module_version(2, 4) == "0.2.4"


def test_algorithm_versions_are_pre_release_with_major_zero():
    assert ALGORITHM_VERSIONS
    for name, version in ALGORITHM_VERSIONS.items():
        assert version.startswith("0."), (
            f"module {name!r} must be a 0.x.y pre-release version, got {version}"
        )
        assert version.count(".") == 2, f"module {name!r} version is not MAJOR.MINOR.PATCH"


@pytest.mark.parametrize("environ", [{}, {MAJOR_APPROVAL_ENV: ""}, {MAJOR_APPROVAL_ENV: "0"}])
def test_major_bump_is_refused_without_explicit_approval(environ):
    with pytest.raises(VersioningError, match="owner approval"):
        ensure_major_approved("major", environ)


@pytest.mark.parametrize("value", ["1", "true", "yes", "on", " TRUE "])
def test_major_bump_is_allowed_with_approval_env(value):
    ensure_major_approved("major", {MAJOR_APPROVAL_ENV: value})


def test_non_major_levels_need_no_approval():
    ensure_major_approved("minor", {})
    ensure_major_approved("patch", {})


def test_staged_version_passes_when_bumped_beyond_head(monkeypatch):
    _stage(
        monkeypatch,
        files="src/sa_app/api/app.py\n",
        project=_pyproject("0.97.0"),
        package=_package("0.97.0"),
        head=_pyproject("0.96.0"),
    )

    assert bump_version.check_staged_version() == Version(0, 97, 0)


def test_staged_version_is_refused_when_head_version_is_reused(monkeypatch):
    _stage(
        monkeypatch,
        files="src/sa_app/api/app.py\n",
        project=_pyproject("0.96.0"),
        package=_package("0.96.0"),
        head=_pyproject("0.96.0"),
    )

    with pytest.raises(VersioningError, match="must be greater than HEAD"):
        bump_version.check_staged_version()


def test_staged_version_is_refused_when_version_files_disagree(monkeypatch):
    _stage(
        monkeypatch,
        files="src/sa_app/api/app.py\n",
        project=_pyproject("0.97.0"),
        package=_package("0.96.0"),
        head=_pyproject("0.96.0"),
    )

    with pytest.raises(VersioningError, match="does not match staged project version"):
        bump_version.check_staged_version()


def test_staged_version_without_staged_files_reuses_head_version(monkeypatch):
    _stage(
        monkeypatch,
        files="",
        project=_pyproject("0.96.0"),
        package=_package("0.96.0"),
        head=_pyproject("0.96.0"),
    )

    assert bump_version.check_staged_version() == Version(0, 96, 0)


def test_staged_version_on_initial_commit_needs_no_head(monkeypatch):
    _stage(
        monkeypatch,
        files="README.md\n",
        project=_pyproject("0.1.0"),
        package=_package("0.1.0"),
        head=None,
    )

    assert bump_version.check_staged_version() == Version(0, 1, 0)


def test_staged_version_requires_both_version_files_in_the_index(monkeypatch):
    _stage(
        monkeypatch,
        files="src/sa_app/api/app.py\n",
        project=None,
        package=_package("0.97.0"),
        head=_pyproject("0.96.0"),
    )

    with pytest.raises(VersioningError, match="missing from the git index"):
        bump_version.check_staged_version()
