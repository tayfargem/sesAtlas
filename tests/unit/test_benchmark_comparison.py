from pathlib import Path

import pytest
from config_factory import updated

from sa_app.benchmark import comparison
from sa_app.config.assembly import ApplicationConfig


def test_compare_models_cleans_temporary_files_when_runtime_creation_fails(tmp_path, monkeypatch):
    enrollment = tmp_path / "enrollment.csv"
    test = tmp_path / "test.csv"
    enrollment.write_text("speaker_id,path\nA,a.wav\n", encoding="utf-8")
    test.write_text("speaker_id,path,is_known\nA,a.wav,true\n", encoding="utf-8")
    created: list[Path] = []
    real_temporary_directory = comparison.tempfile.TemporaryDirectory

    def tracked_temporary_directory(*args, **kwargs):
        directory = real_temporary_directory(*args, **kwargs)
        created.append(Path(directory.name))
        return directory

    monkeypatch.setattr(comparison.tempfile, "TemporaryDirectory", tracked_temporary_directory)
    monkeypatch.setattr(
        comparison,
        "create_services",
        lambda config: (_ for _ in ()).throw(RuntimeError("runtime unavailable")),
    )
    config = ApplicationConfig()
    config = updated(config, benchmark={"models": ["fake_deterministic"]})

    with pytest.raises(RuntimeError, match="runtime unavailable"):
        comparison.compare_models(config, enrollment, test)

    assert created
    assert not created[0].exists()
