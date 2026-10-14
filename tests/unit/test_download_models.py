import hashlib
import importlib.util
import json
import sys
from pathlib import Path


def load_download_script():
    scripts_dir = Path(__file__).parents[2] / "scripts"
    sys.path.insert(0, str(scripts_dir))
    script_path = scripts_dir / "download_models.py"
    spec = importlib.util.spec_from_file_location("download_models", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_provider_uses_reviewed_default_revision(monkeypatch, tmp_path):
    script = load_download_script()
    downloaded = {}

    def fake_download(root, revision):
        downloaded["root"] = root
        downloaded["revision"] = revision
        return {"revision": revision, "files": {}}

    monkeypatch.setattr(script, "download_campplus", fake_download)
    monkeypatch.setattr(
        sys,
        "argv",
        ["download_models.py", "campplus", "--models-dir", str(tmp_path)],
    )

    script.main()

    assert downloaded == {
        "root": tmp_path,
        "revision": script.DEFAULT_REVISIONS["campplus"],
    }
    manifest = json.loads((tmp_path / "model-manifest.json").read_text(encoding="utf-8"))
    assert manifest["campplus"]["revision"] == script.DEFAULT_REVISIONS["campplus"]


def test_list_revisions_does_not_require_provider(monkeypatch, capsys):
    script = load_download_script()
    monkeypatch.setattr(sys, "argv", ["download_models.py", "--list-revisions"])

    script.main()

    output = capsys.readouterr().out
    for provider, revision in script.DEFAULT_REVISIONS.items():
        assert f"{provider}: {revision}" in output


def test_hashes_ignore_python_cache_artifacts(tmp_path):
    script = load_download_script()
    (tmp_path / "model.bin").write_bytes(b"model")
    cache = tmp_path / "repository" / "__pycache__"
    cache.mkdir(parents=True)
    (cache / "module.cpython-311.pyc").write_bytes(b"cache")
    (tmp_path / "compiled.pyo").write_bytes(b"optimized cache")

    assert set(script.hashes(tmp_path)) == {"model.bin"}


def test_emotion2vec_downloader_uses_pinned_revision(monkeypatch, tmp_path):
    script = load_download_script()
    observed = {}

    def fake_download(root, model_name, revision):
        observed.update(root=root, model=model_name, revision=revision)
        return {"revision": revision, "files": {}}

    monkeypatch.setattr(script, "download_emotion2vec", fake_download)
    monkeypatch.setattr(
        sys,
        "argv",
        ["download_models.py", "emotion2vec_plus_base", "--models-dir", str(tmp_path)],
    )
    script.main()

    assert observed == {
        "root": tmp_path,
        "model": "emotion2vec_plus_base",
        "revision": script.DEFAULT_REVISIONS["emotion2vec_plus_base"],
    }


def test_verified_model_is_not_downloaded_again(monkeypatch, tmp_path, capsys):
    script = load_download_script()
    artifact_root = tmp_path / "emotion2vec" / "emotion2vec_plus_base"
    artifact_root.mkdir(parents=True)
    artifact = artifact_root / "model.pt"
    artifact.write_bytes(b"immutable model")
    revision = script.DEFAULT_REVISIONS["emotion2vec_plus_base"]
    manifest = {
        "emotion2vec_plus_base": {
            "revision": revision,
            "root": "emotion2vec/emotion2vec_plus_base",
            "files": {"model.pt": hashlib.sha256(artifact.read_bytes()).hexdigest()},
        }
    }
    (tmp_path / "model-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def unexpected_download(*_args):
        raise AssertionError("verified model should not be downloaded")

    monkeypatch.setattr(script, "download_emotion2vec", unexpected_download)
    monkeypatch.setattr(
        sys,
        "argv",
        ["download_models.py", "emotion2vec_plus_base", "--models-dir", str(tmp_path)],
    )

    script.main()

    assert "Using verified emotion2vec_plus_base" in capsys.readouterr().out


def test_antalia_mini_downloader_uses_pinned_revision(monkeypatch, tmp_path):
    script = load_download_script()
    observed = {}

    def fake_download(root, revision):
        observed.update(root=root, revision=revision)
        return {"revision": revision, "files": {}}

    monkeypatch.setattr(script, "download_antalia_mini", fake_download)
    monkeypatch.setattr(
        sys,
        "argv",
        ["download_models.py", "antalia_mini", "--models-dir", str(tmp_path)],
    )
    script.main()

    assert observed == {
        "root": tmp_path,
        "revision": script.DEFAULT_REVISIONS["antalia_mini"],
    }


def test_antalia_mini_downloader_verifies_config_checksums(monkeypatch, tmp_path):
    import types

    script = load_download_script()
    observed = {}

    def fake_snapshot_download(repo, *, revision, local_dir, allow_patterns):
        target = Path(local_dir)
        target.mkdir(parents=True, exist_ok=True)
        (target / "acoustic.safetensors").write_bytes(b"acoustic")
        (target / "vocoder.safetensors").write_bytes(b"vocoder")
        (target / "config.json").write_text(
            json.dumps(
                {
                    "files": {
                        "acoustic.safetensors": {"sha256": hashlib.sha256(b"acoustic").hexdigest()},
                        "vocoder.safetensors": {"sha256": hashlib.sha256(b"vocoder").hexdigest()},
                    }
                }
            ),
            encoding="utf-8",
        )
        observed.update(repo=repo, revision=revision, allow_patterns=tuple(allow_patterns))
        return str(target)

    fake_hub = types.SimpleNamespace(snapshot_download=fake_snapshot_download)
    monkeypatch.setitem(sys.modules, "huggingface_hub", fake_hub)

    entry = script.download_antalia_mini(tmp_path, "pinned-rev")

    assert observed["repo"] == "cloud0day3/antalia-mini"
    assert observed["revision"] == "pinned-rev"
    assert "acoustic.fp16.safetensors" not in observed["allow_patterns"]
    assert entry["root"] == "antalia_mini/release"
    assert "acoustic.safetensors" in entry["files"]


def test_antalia_mini_downloader_rejects_checksum_mismatch(monkeypatch, tmp_path):
    import types

    script = load_download_script()

    def fake_snapshot_download(repo, *, revision, local_dir, allow_patterns):
        target = Path(local_dir)
        target.mkdir(parents=True, exist_ok=True)
        (target / "acoustic.safetensors").write_bytes(b"tampered")
        (target / "config.json").write_text(
            json.dumps({"files": {"acoustic.safetensors": {"sha256": "0" * 64}}}),
            encoding="utf-8",
        )
        return str(target)

    fake_hub = types.SimpleNamespace(snapshot_download=fake_snapshot_download)
    monkeypatch.setitem(sys.modules, "huggingface_hub", fake_hub)

    import pytest

    with pytest.raises(ValueError, match="checksum mismatch"):
        script.download_antalia_mini(tmp_path, "pinned-rev")
