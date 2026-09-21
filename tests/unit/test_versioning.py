import pytest

from scripts.bump_version import (
    VALID_TYPES,
    Version,
    VersioningError,
    package_version,
    project_version,
    replace_package_version,
    replace_project_version,
    validate_commit_type,
)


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
