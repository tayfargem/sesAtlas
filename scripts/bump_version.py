from __future__ import annotations

import argparse
import os
import re
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT_FILE = ROOT / "pyproject.toml"
PACKAGE_VERSION_FILE = ROOT / "src" / "sa_app" / "__init__.py"
CHANGELOG_FILE = ROOT / "CHANGELOG.md"
VALID_TYPES = ("fix", "feat", "release", "docs", "test", "maint")
MAJOR_APPROVAL_ENV = "SESATLAS_APPROVE_MAJOR"
TRUTHY_ENV_VALUES = ("1", "true", "yes", "on")
LEVEL_TYPES = {
    "major": ("release",),
    "minor": ("feat",),
    "patch": ("fix", "docs", "test", "maint"),
}
SEMVER_PATTERN = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
PROJECT_SECTION_PATTERN = re.compile(r"(?ms)^\[project\]\s*$.*?(?=^\[|\Z)")
VERSION_LINE_PATTERN = re.compile(
    r'(?m)^(?P<prefix>version\s*=\s*")(?P<version>[^"\r\n]+)(?P<suffix>"\s*)$'
)
PACKAGE_VERSION_PATTERN = re.compile(
    r'(?m)^(?P<prefix>__version__\s*=\s*")(?P<version>[^"\r\n]+)(?P<suffix>"\s*)$'
)


class VersioningError(RuntimeError):
    pass


@dataclass(frozen=True, order=True)
class Version:
    major: int
    minor: int
    patch: int

    @classmethod
    def parse(cls, value: str) -> Version:
        match = SEMVER_PATTERN.fullmatch(value)
        if match is None:
            raise VersioningError(
                f"Version must use MAJOR.MINOR.PATCH without prefixes or suffixes: {value!r}"
            )
        return cls(*(int(part) for part in match.groups()))

    def bump(self, level: str) -> Version:
        if level == "major":
            return Version(self.major + 1, 0, 0)
        if level == "minor":
            return Version(self.major, self.minor + 1, 0)
        if level == "patch":
            return Version(self.major, self.minor, self.patch + 1)
        raise VersioningError(f"Unsupported version bump level: {level}")

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


def project_version(text: str) -> Version:
    project_match = PROJECT_SECTION_PATTERN.search(text)
    if project_match is None:
        raise VersioningError("pyproject.toml does not contain a [project] section")
    matches = list(VERSION_LINE_PATTERN.finditer(project_match.group(0)))
    if len(matches) != 1:
        raise VersioningError("[project] must contain exactly one version field")
    return Version.parse(matches[0].group("version"))


def replace_project_version(text: str, version: Version) -> str:
    project_match = PROJECT_SECTION_PATTERN.search(text)
    if project_match is None:
        raise VersioningError("pyproject.toml does not contain a [project] section")
    section = project_match.group(0)
    matches = list(VERSION_LINE_PATTERN.finditer(section))
    if len(matches) != 1:
        raise VersioningError("[project] must contain exactly one version field")
    version_match = matches[0]
    replacement = f"{version_match.group('prefix')}{version}{version_match.group('suffix')}"
    updated_section = (
        section[: version_match.start()] + replacement + section[version_match.end() :]
    )
    return text[: project_match.start()] + updated_section + text[project_match.end() :]


def package_version(text: str) -> Version:
    matches = list(PACKAGE_VERSION_PATTERN.finditer(text))
    if len(matches) != 1:
        raise VersioningError("package __init__.py must contain exactly one __version__ field")
    return Version.parse(matches[0].group("version"))


def replace_package_version(text: str, version: Version) -> str:
    matches = list(PACKAGE_VERSION_PATTERN.finditer(text))
    if len(matches) != 1:
        raise VersioningError("package __init__.py must contain exactly one __version__ field")
    match = matches[0]
    replacement = f"{match.group('prefix')}{version}{match.group('suffix')}"
    return text[: match.start()] + replacement + text[match.end() :]


def _git(*arguments: str, capture_output: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=capture_output,
    )


def _git_content(revision: str) -> str | None:
    """Return a git blob's content, or None when the revision does not exist."""
    result = subprocess.run(
        ["git", "show", revision],
        cwd=ROOT,
        check=False,
        text=True,
        capture_output=True,
    )
    return result.stdout if result.returncode == 0 else None


#: Git revisions of the version files in the index and at HEAD, used by the
#: staged version check (`check --staged`) driven from the pre-commit hook.
_PROJECT_RELATIVE = PROJECT_FILE.relative_to(ROOT).as_posix()
_PACKAGE_RELATIVE = PACKAGE_VERSION_FILE.relative_to(ROOT).as_posix()
INDEX_PROJECT_REF = f":{_PROJECT_RELATIVE}"
INDEX_PACKAGE_REF = f":{_PACKAGE_RELATIVE}"
HEAD_PROJECT_REF = f"HEAD:{_PROJECT_RELATIVE}"


def _ensure_version_files_are_clean() -> None:
    result = _git(
        "status",
        "--porcelain",
        "--",
        str(PROJECT_FILE),
        str(PACKAGE_VERSION_FILE),
        capture_output=True,
    )
    if result.stdout.strip():
        raise VersioningError(
            "Version files have staged or unstaged changes; commit or restore them before bumping"
        )


def validate_commit_type(level: str, commit_type: str) -> None:
    if level not in LEVEL_TYPES:
        raise VersioningError(f"Unsupported version bump level: {level}")
    if commit_type not in VALID_TYPES:
        raise VersioningError(
            f"Unsupported commit type {commit_type!r}; choose from {', '.join(VALID_TYPES)}"
        )
    if commit_type not in LEVEL_TYPES[level]:
        allowed = ", ".join(LEVEL_TYPES[level])
        raise VersioningError(f"A {level} bump requires one of these types: {allowed}")


def ensure_major_approved(level: str, environ: Mapping[str, str] | None = None) -> None:
    """Require explicit owner approval before a major (1.0.0) version bump.

    While SesAtlas is in active development MAJOR stays 0; a major bump is reserved
    for an owner-approved 1.0.0 release and is refused unless the caller sets
    ``SESATLAS_APPROVE_MAJOR=1`` (or ``true``/``yes``/``on``) in the environment.
    """
    if level != "major":
        return
    env = os.environ if environ is None else environ
    if env.get(MAJOR_APPROVAL_ENV, "").strip().lower() not in TRUTHY_ENV_VALUES:
        raise VersioningError(
            "Major bumps require explicit owner approval: set "
            f"{MAJOR_APPROVAL_ENV}=1 to release a 1.0.0 version"
        )


def prepend_changelog_entry(
    version: Version, commit_type: str, description: str, details: str
) -> None:
    """Insert a dated release entry for `version` at the top of the CHANGELOG."""
    from datetime import date

    entry = (
        f"## [{version}] - {date.today().isoformat()}\n"
        f"\n"
        f"- {commit_type}: {description.strip()}. {details.strip()}\n\n"
    )
    text = CHANGELOG_FILE.read_text(encoding="utf-8") if CHANGELOG_FILE.exists() else ""
    marker = "## ["
    position = text.find(marker)
    if position == -1:
        text = f"# Changelog\n\n{entry}{text}"
    else:
        text = text[:position] + entry + text[position:]
    CHANGELOG_FILE.write_text(text, encoding="utf-8")


def bump_and_commit(level: str, commit_type: str, description: str, details: str) -> Version:
    validate_commit_type(level, commit_type)
    ensure_major_approved(level)
    if not description.strip() or not details.strip():
        raise VersioningError("Commit description and details must not be empty")
    _ensure_version_files_are_clean()
    project_text = PROJECT_FILE.read_text(encoding="utf-8")
    package_text = PACKAGE_VERSION_FILE.read_text(encoding="utf-8")
    current = project_version(project_text)
    if package_version(package_text) != current:
        raise VersioningError("pyproject.toml and package __version__ are not synchronized")
    updated = current.bump(level)
    PROJECT_FILE.write_text(replace_project_version(project_text, updated), encoding="utf-8")
    PACKAGE_VERSION_FILE.write_text(
        replace_package_version(package_text, updated), encoding="utf-8"
    )
    prepend_changelog_entry(updated, commit_type, description, details)
    try:
        _git("add", "--", str(PROJECT_FILE), str(PACKAGE_VERSION_FILE), str(CHANGELOG_FILE))
        _git(
            "commit",
            "-m",
            f"{commit_type}(sesatlas {updated}): {description.strip()}",
            "-m",
            details.strip(),
        )
    except subprocess.CalledProcessError as exc:
        raise VersioningError(
            f"Version was updated to {updated}, but the automatic commit failed"
        ) from exc
    return updated


def check_version(greater_than: str | None = None) -> Version:
    current = project_version(PROJECT_FILE.read_text(encoding="utf-8"))
    packaged = package_version(PACKAGE_VERSION_FILE.read_text(encoding="utf-8"))
    if packaged != current:
        raise VersioningError(
            f"Package version {packaged} does not match project version {current}"
        )
    if greater_than is not None:
        result = _git("show", f"{greater_than}:pyproject.toml", capture_output=True)
        previous = project_version(result.stdout)
        if current <= previous:
            raise VersioningError(
                f"Version {current} must be greater than {previous} from {greater_than}"
            )
    return current


def check_staged_version() -> Version:
    """Validate that the staged (index) tree carries a new, synchronized version.

    Every SesAtlas commit must carry a version unused on the branch, so a commit
    whose staged tree reuses or lowers HEAD's version is refused. Merge commits
    are skipped by the pre-commit hook before this runs; amend/fixup!/revert
    commits bypass it with `git commit --no-verify`.
    """
    project_text = _git_content(INDEX_PROJECT_REF)
    package_text = _git_content(INDEX_PACKAGE_REF)
    if project_text is None or package_text is None:
        raise VersioningError("Version files are missing from the git index")
    staged_version = project_version(project_text)
    if package_version(package_text) != staged_version:
        raise VersioningError(
            f"Staged package version does not match staged project version {staged_version}"
        )
    staged_files = _git("diff", "--cached", "--name-only", capture_output=True).stdout
    if not staged_files.strip():
        # Nothing staged (e.g. `git commit --allow-empty`): the commit carries
        # no tree change, so there is no bump to require.
        return staged_version
    head_text = _git_content(HEAD_PROJECT_REF)
    if head_text is None:
        return staged_version  # Initial commit: no previous version to beat.
    head_version = project_version(head_text)
    if staged_version <= head_version:
        raise VersioningError(
            f"Staged version {staged_version} must be greater than HEAD version "
            f"{head_version}; stage a version bump, or bypass with "
            "`git commit --no-verify` for amend/fixup!/revert commits"
        )
    return staged_version


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate or bump the SesAtlas semantic version")
    subcommands = parser.add_subparsers(dest="command", required=True)
    bump = subcommands.add_parser("bump", help="Update pyproject.toml and create a git commit")
    bump.add_argument("level", choices=("major", "minor", "patch"))
    bump.add_argument("--type", required=True, choices=VALID_TYPES, dest="commit_type")
    bump.add_argument("--description", required=True, help="Short commit subject summary")
    bump.add_argument("--details", required=True, help="Brief explanatory commit body")
    check = subcommands.add_parser("check", help="Validate the current semantic version")
    check.add_argument("--greater-than", metavar="GIT_REF")
    check.add_argument(
        "--staged",
        action="store_true",
        help="Validate the staged (index) version instead of the working tree",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "bump":
            version = bump_and_commit(args.level, args.commit_type, args.description, args.details)
            print(f"Version bumped and committed: {version}")
        elif args.staged:
            version = check_staged_version()
            print(f"Staged version is valid: {version}")
        else:
            version = check_version(args.greater_than)
            print(f"Version is valid: {version}")
    except (VersioningError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
