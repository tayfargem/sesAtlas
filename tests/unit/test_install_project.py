import importlib.util
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


def load_install_script():
    scripts_dir = ROOT / "scripts"
    sys.path.insert(0, str(scripts_dir))
    script_path = scripts_dir / "install_project.py"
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
        "-e",
        ".[full,dev]",
    )
    assert [command[2] for command in commands[1:]] == [
        "campplus",
        "emotion2vec_plus_base",
        "fireredvad",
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


def test_tts_model_group_resolves_to_antalia_mini():
    script = load_install_script()

    assert script.resolve_models("tts") == ("antalia_mini",)
    # The default installation must not pull the optional TTS snapshot.
    assert "antalia_mini" not in script.resolve_models("default")


def test_optional_stt_type_imports_do_not_require_model_extras():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    wheel = project["tool"]["hatch"]["build"]["targets"]["wheel"]
    first_party = project["tool"]["ruff"]["lint"]["isort"]["known-first-party"]
    ignored_modules = {
        module
        for override in project["tool"]["mypy"]["overrides"]
        if override.get("ignore_missing_imports")
        for module in override["module"]
    }

    assert wheel["packages"] == [
        "src/sa_app",
        "src/sa_core",
        "src/sa_emotion",
        "src/sa_speaker",
        "src/sa_stt",
        "src/sa_tts",
    ]
    assert "force-include" not in wheel
    packaged_logo = ROOT / "src" / "sa_app" / "_assets" / "sesAtlas.jpeg"
    canonical_logo = ROOT / "assets" / "logo" / "sesAtlas.jpeg"
    assert packaged_logo.is_file(), "wheel-shipped logo missing from the package assets"
    assert canonical_logo.is_file(), "canonical logo missing from assets/logo"
    assert packaged_logo.stat().st_size <= canonical_logo.stat().st_size, (
        "packaged logo must stay a web-optimized rendition of assets/logo/sesAtlas.jpeg"
    )
    assert first_party == [
        "sa_app",
        "sa_core",
        "sa_emotion",
        "sa_speaker",
        "sa_stt",
        "sa_tts",
    ]
    assert "faster_whisper.*" in ignored_modules
    assert "torch.*" in ignored_modules
    assert "torchaudio.*" in ignored_modules
    assert "transformers.*" in ignored_modules
