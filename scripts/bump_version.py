from __future__ import annotations

import argparse
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT_FILE = ROOT / "pyproject.toml"
SEMVER_PATTERN = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
PROJECT_SECTION_PATTERN = re.compile(r"(?ms)^\[project\]\s*$.*?(?=^\[|\Z)")
VERSION_LINE_PATTERN = re.compile(
    r'(?m)^(?P<prefix>version\s*=\s*")(?P<version>[^"\r\n]+)(?P<suffix>"\s*)$'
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
    replacement = (
        f'{version_match.group("prefix")}{version}{version_match.group("suffix")}'
    )
    updated_section = (
        section[: version_match.start()]
        + replacement
        + section[version_match.end() :]
    )
    return text[: project_match.start()] + updated_section + text[project_match.end() :]


def _git(*arguments: str, capture_output: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=capture_output,
    )


def _ensure_project_file_is_clean() -> None:
    result = _git("status", "--porcelain", "--", str(PROJECT_FILE), capture_output=True)
    if result.stdout.strip():
        raise VersioningError(
            "pyproject.toml has staged or unstaged changes; commit or restore them before bumping"
        )


def bump_and_commit(level: str) -> Version:
    _ensure_project_file_is_clean()
    original = PROJECT_FILE.read_text(encoding="utf-8")
    current = project_version(original)
    updated = current.bump(level)
    PROJECT_FILE.write_text(replace_project_version(original, updated), encoding="utf-8")
    try:
        _git("add", "--", str(PROJECT_FILE))
        _git("commit", "-m", f"chore(release): bump version to {updated}")
    except subprocess.CalledProcessError as exc:
        raise VersioningError(
            f"Version was updated to {updated}, but the automatic commit failed"
        ) from exc
    return updated


def check_version(greater_than: str | None = None) -> Version:
    current = project_version(PROJECT_FILE.read_text(encoding="utf-8"))
    if greater_than is not None:
        result = _git("show", f"{greater_than}:pyproject.toml", capture_output=True)
        previous = project_version(result.stdout)
        if current <= previous:
            raise VersioningError(
                f"Version {current} must be greater than {previous} from {greater_than}"
            )
    return current


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate or bump the SesAtlas semantic version")
    subcommands = parser.add_subparsers(dest="command", required=True)
    bump = subcommands.add_parser("bump", help="Update pyproject.toml and create a git commit")
    bump.add_argument("level", choices=("major", "minor", "patch"))
    check = subcommands.add_parser("check", help="Validate the current semantic version")
    check.add_argument("--greater-than", metavar="GIT_REF")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "bump":
            version = bump_and_commit(args.level)
            print(f"Version bumped and committed: {version}")
        else:
            version = check_version(args.greater_than)
            print(f"Version is valid: {version}")
    except (VersioningError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
