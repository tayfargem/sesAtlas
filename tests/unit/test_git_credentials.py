import subprocess

import pytest

from scripts.check_git_credentials import (
    CredentialError,
    credential_identity,
    github_https_target,
    parse_credential_output,
)


def test_github_https_target_extracts_credential_fields():
    assert github_https_target("https://github.com/example/sesAtlas.git") == (
        "https",
        "github.com",
        "example/sesAtlas.git",
    )


@pytest.mark.parametrize(
    "remote_url",
    [
        "git@github.com:example/sesAtlas.git",
        "https://gitlab.com/example/sesAtlas.git",
        "file:///tmp/sesAtlas.git",
    ],
)
def test_non_github_https_remotes_skip_credential_helper(remote_url):
    assert github_https_target(remote_url) is None


def test_credential_parser_preserves_equals_in_token():
    fields = parse_credential_output("username=developer\npassword=secret=value\n")

    assert fields == {"username": "developer", "password": "secret=value"}


def test_credential_identity_never_returns_secret(monkeypatch):
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=["git", "credential", "fill"],
            returncode=0,
            stdout="username=developer\npassword=top-secret\n",
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert credential_identity("https://github.com/example/sesAtlas.git") == "developer"


def test_missing_token_stops_push_without_exposing_output(monkeypatch):
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=["git", "credential", "fill"],
            returncode=0,
            stdout="username=developer\n",
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(CredentialError, match="token is missing"):
        credential_identity("https://github.com/example/sesAtlas.git")
