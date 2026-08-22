import importlib.util
import sys
from pathlib import Path

import pytest


def load_install_script():
    script_path = Path(__file__).parents[2] / "scripts" / "install_project.py"
    spec = importlib.util.spec_from_file_location("install_project", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_default_install_includes_dependencies_and_profile_models(monkeypatch):
    script = load_install_script()
    commands = []
    monkeypatch.setattr(script, "run", lambda command: commands.append(tuple(command)))
    monkeypatch.setattr(script.shutil, "which", lambda _name: None)

    script.main(["--skip-hooks"])

    assert commands[0] == (
        sys.executable,
        "-m",
        "pip",
        "install",
        "-c",
        "constraints/compatible.txt",
        "-e",
        ".[full,dev]",
    )
    assert [command[2] for command in commands[1:]] == [
        "campplus",
        "emotion2vec_plus_base",
    ]


def test_runtime_only_and_custom_models(monkeypatch):
    script = load_install_script()
    commands = []
    monkeypatch.setattr(script, "run", lambda command: commands.append(tuple(command)))

    script.main(
        [
            "--skip-hooks",
            "--without-dev",
            "--models",
            "emotion2vec_plus_large,diarization",
        ]
    )

    assert commands[0][-1] == ".[full]"
    assert [command[2] for command in commands[1:]] == [
        "emotion2vec_plus_large",
        "diarization",
    ]


def test_invalid_model_selection_is_rejected():
    script = load_install_script()

    with pytest.raises(SystemExit):
        script.main(["--skip-hooks", "--skip-dependencies", "--models", "moving-latest"])
