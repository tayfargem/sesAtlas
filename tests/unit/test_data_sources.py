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


def test_folder_statistics_count_first_level_folders_as_speakers(tmp_path, tone_factory):
    root = tmp_path / "voxforge"
    for speaker in ("speaker-a", "speaker-b"):
        nested = root / speaker / "wav"
        nested.mkdir(parents=True)
        tone_factory(f"{speaker}.wav", 300).replace(nested / "sample.wav")
    flat = tmp_path / "flat"
    flat.mkdir()
    tone_factory("flat.wav", 300).replace(flat / "loose.wav")
    registry = DataSourceRegistry(tmp_path / "sources.json")

    nested_source = registry.add("Nested", root, "folder")
    flat_source = registry.add("Flat", flat, "folder")

    assert nested_source["stats"]["fileCount"] == 2
    assert nested_source["stats"]["speakerCount"] == 2
    assert flat_source["stats"]["fileCount"] == 1
    assert flat_source["stats"]["speakerCount"] == 0


def test_speaker_pattern_merges_session_folders_into_unique_speakers(tmp_path, tone_factory):
    import pytest


    root = tmp_path / "voxforge"
    for name in ("aliperk-20150308-yyz", "aliperk-20150309-aab", "TR-x-20170211-ccr"):
        session = root / name
        (session / "wav").mkdir(parents=True)
        tone_factory(f"{name}.wav", 300).replace(session / "wav" / "tr-0001.wav")
    registry = DataSourceRegistry(tmp_path / "sources.json")
    pattern = r"^([^-]+)-\d{8}-[^-]+$"

    source = registry.add("VoxForge", root, "folder", speaker_id_pattern=pattern)

    assert source["speakerIdPattern"] == pattern
    assert source["stats"]["speakerCount"] == 1
    assert source["stats"]["fileCount"] == 2
    inventory = registry.inventory(source["id"])
    assert [item["speakerId"] for item in inventory] == ["aliperk"]

    updated = registry.update(
        source["id"], speaker_id_pattern=None, pattern_changed=True
    )
    assert updated["speakerIdPattern"] is None
    assert updated["stats"]["speakerCount"] == 3
    assert updated["stats"]["fileCount"] == 3

    with pytest.raises(ValueError, match="capture group"):
        registry.add("Broken", root, "folder", speaker_id_pattern=r"^[^-]+-")
    with pytest.raises(ValueError, match="Invalid speakerIdPattern"):
        registry.add("Broken", root, "folder", speaker_id_pattern="([unclosed")


def test_folder_inventory_without_pattern_keeps_whole_folder_names(tmp_path, tone_factory):
    from speaker_recognition.data_sources import folder_inventory

    root = tmp_path / "plain"
    (root / "one").mkdir(parents=True)
    tone_factory("one.wav", 300).replace(root / "one" / "a.wav")
    (root / ".hidden").mkdir()
    tone_factory("h.wav", 300).replace(root / ".hidden" / "b.wav")

    inventory = folder_inventory(root)

    assert [item["speakerId"] for item in inventory] == [".hidden", "one"]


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
