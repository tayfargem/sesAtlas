import pytest

from speaker_recognition.data_sources import DataSourceRegistry, folder_inventory


def test_folder_data_source_statistics_are_persisted(tmp_path, tone_factory):
    root = tmp_path / "dataset"
    speaker = root / "speaker-a"
    speaker.mkdir(parents=True)
    tone_factory("temporary.wav", 300).replace(speaker / "sample.wav")
    registry = DataSourceRegistry(tmp_path / "sources.json")

    source = registry.add("Baseline", root, "folder")

    assert source["stats"]["fileCount"] == 1
    assert source["stats"]["speakerCount"] == 1
    assert source["stats"]["totalDurationSeconds"] == 0.5
    assert registry.list()[0]["name"] == "Baseline"


def test_folder_inventory_and_audio_resolution_are_source_scoped(tmp_path, tone_factory):
    root = tmp_path / "dataset"
    speaker = root / "speaker-a"
    speaker.mkdir(parents=True)
    tone_factory("inventory.wav", 440).replace(speaker / "sample.wav")
    registry = DataSourceRegistry(tmp_path / "sources.json")
    source = registry.add("Dataset", root, "folder")

    assert folder_inventory(root) == [
        {"speakerId": "speaker-a", "fileCount": 1, "files": ["speaker-a/sample.wav"]}
    ]
    assert registry.resolve_audio(source["id"], "speaker-a/sample.wav").is_file()
    with pytest.raises(ValueError, match="already registered"):
        registry.add("Duplicate", root, "folder")
    with pytest.raises(ValueError, match="outside"):
        registry.resolve_audio(source["id"], "../outside.wav")


def test_registry_quarantines_invalid_json_and_reports_warning(tmp_path):
    path = tmp_path / "sources.json"
    path.write_text("{broken", encoding="utf-8")
    registry = DataSourceRegistry(path)

    assert registry.list() == []
    assert registry.warning is not None
    assert not path.exists()
    assert len(list(tmp_path.glob("sources.json.*.corrupt"))) == 1


def test_registry_persists_versioned_validated_catalog(tmp_path, tone_factory):
    root = tmp_path / "dataset"
    root.mkdir()
    tone_factory("source.wav", 300).replace(root / "sample.wav")
    path = tmp_path / "sources.json"

    DataSourceRegistry(path).add("Dataset", root, "folder")

    assert '"schemaVersion": 1' in path.read_text(encoding="utf-8")


def test_registered_source_path_and_name_can_be_updated_after_move(tmp_path, tone_factory):
    original = tmp_path / "original"
    moved = tmp_path / "moved"
    original.mkdir()
    tone_factory("move.wav", 300).replace(original / "sample.wav")
    registry = DataSourceRegistry(tmp_path / "sources.json")
    source = registry.add("Original", original, "folder")
    original.rename(moved)

    updated = registry.update(source["id"], name="Moved", path=moved)

    assert updated["name"] == "Moved"
    assert updated["path"] == str(moved.resolve())
    assert updated["stats"]["fileCount"] == 1
