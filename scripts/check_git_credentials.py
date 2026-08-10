from __future__ import annotations

import argparse
import subprocess
from urllib.parse import urlsplit


class CredentialError(RuntimeError):
    pass


def github_https_target(remote_url: str) -> tuple[str, str, str] | None:
    parsed = urlsplit(remote_url)
    if parsed.scheme not in {"http", "https"} or parsed.hostname != "github.com":
        return None
    return parsed.scheme, parsed.hostname, parsed.path.lstrip("/")


def parse_credential_output(output: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in output.splitlines():
        key, separator, value = line.partition("=")
        if separator and key:
            fields[key] = value
    return fields


def credential_identity(remote_url: str) -> str | None:
    target = github_https_target(remote_url)
    if target is None:
        return None
    protocol, host, path = target
    request = f"protocol={protocol}\nhost={host}\npath={path}\n\n"
    result = subprocess.run(
        ["git", "credential", "fill"],
        input=request,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise CredentialError("Git credential helper could not provide GitHub credentials")
    fields = parse_credential_output(result.stdout)
    username = fields.get("username", "").strip()
    secret = fields.get("password", "").strip()
    if not username or not secret:
        raise CredentialError(
            "GitHub username or token is missing from the configured credential helper"
        )
    return username


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check GitHub HTTPS credentials without displaying the secret"
    )
    parser.add_argument("remote_name")
    parser.add_argument("remote_url")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        username = credential_identity(args.remote_url)
    except CredentialError as exc:
        parser.error(f"{exc}. Configure Git Credential Manager before pushing")
    if username is not None:
        print(f"GitHub credential check passed for {username}; secret was not displayed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
