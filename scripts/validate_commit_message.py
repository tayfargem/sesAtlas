"""Validate repository commit subjects against the SesAtlas convention."""

from __future__ import annotations

import re
import sys
from pathlib import Path

SUBJECT_PATTERN = re.compile(
    r"^(fix|feat|release|docs|test|maint)\(sesatlas \d+\.\d+\.\d+\): \S.*$"
)
GENERATED_PREFIXES = ("Merge ", 'Revert "', "fixup! ", "squash! ")


def is_valid_subject(subject: str) -> bool:
    return subject.startswith(GENERATED_PREFIXES) or SUBJECT_PATTERN.fullmatch(subject) is not None


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        print("Usage: validate_commit_message.py <commit-message-file>", file=sys.stderr)
        return 2
    message_path = Path(arguments[0])
    subject = message_path.read_text(encoding="utf-8-sig").splitlines()[0].strip()
    if is_valid_subject(subject):
        return 0
    print(
        "Invalid commit subject. Expected: "
        "{fix|feat|release|docs|test|maint}(sesatlas MAJOR.MINOR.PATCH): summary",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
