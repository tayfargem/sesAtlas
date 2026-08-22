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
