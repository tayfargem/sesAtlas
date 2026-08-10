import importlib.util
import json
import sys
from pathlib import Path


def load_download_script():
    script_path = Path(__file__).parents[2] / "scripts" / "download_models.py"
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
