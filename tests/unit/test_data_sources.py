import json

import pytest

from sa_app.data_sources import (
    DataSourceRegistry,
    folder_inventory,
    library_store_stats,
)


def test_library_store_stats_count_files_and_speaker_folders(tmp_path, tone_factory):
    root = tmp_path / "store"
    for speaker in ("s1", "s2"):
        nested = root / speaker / "model"
        nested.mkdir(parents=True)
        tone_factory(f"{speaker}.wav", 300).replace(nested / "sample.wav")

    stats = library_store_stats(root)

    assert stats["fileCount"] == 2
    assert stats["speakerCount"] == 2
    assert stats["totalBytes"] > 0
    assert stats["totalDurationSeconds"] == 0.0


def test_library_store_stats_are_zero_when_store_is_missing(tmp_path):
    assert library_store_stats(tmp_path / "missing") == {
        "fileCount": 0,
        "speakerCount": 0,
        "totalBytes": 0,
        "totalDurationSeconds": 0.0,
    }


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

    updated = registry.update(source["id"], speaker_id_pattern=None, pattern_changed=True)
    assert updated["speakerIdPattern"] is None
    assert updated["stats"]["speakerCount"] == 3
    assert updated["stats"]["fileCount"] == 3

    with pytest.raises(ValueError, match="capture group"):
        registry.add("Broken", root, "folder", speaker_id_pattern=r"^[^-]+-")
    with pytest.raises(ValueError, match="Invalid speakerIdPattern"):
        registry.add("Broken", root, "folder", speaker_id_pattern="([unclosed")


def test_folder_inventory_without_pattern_keeps_whole_folder_names(tmp_path, tone_factory):
    from sa_app.data_sources import folder_inventory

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


def test_registry_quarantines_invalid_json_and_reports_warning(tmp_path, tone_factory):
    import sqlite3

    path = tmp_path / "sources.json"
    path.write_text("{broken", encoding="utf-8")
    registry = DataSourceRegistry(path)

    assert registry.list() == []
    assert registry.warning is not None
    assert len(list(tmp_path.glob("sources.json.*.corrupt"))) == 1
    with path.open("rb") as handle:
        assert handle.read(16) == b"SQLite format 3\x00"
    sqlite3.connect(path).execute("SELECT name FROM sqlite_master").fetchall()
    root = tmp_path / "dataset"
    root.mkdir()
    tone_factory("source.wav", 300).replace(root / "sample.wav")
    assert registry.add("Dataset", root, "folder")["id"]


def test_registry_persists_sources_across_instances(tmp_path, tone_factory):
    root = tmp_path / "dataset"
    root.mkdir()
    tone_factory("source.wav", 300).replace(root / "sample.wav")
    path = tmp_path / "sources.json"

    added = DataSourceRegistry(path).add("Dataset", root, "folder")

    fresh = DataSourceRegistry(path)
    assert fresh.list() == [added]
    assert fresh.get(added["id"])["name"] == "Dataset"


def test_registry_delete_removes_row_and_unknown_ids_raise(tmp_path, tone_factory):
    root = tmp_path / "dataset"
    root.mkdir()
    tone_factory("source.wav", 300).replace(root / "sample.wav")
    registry = DataSourceRegistry(tmp_path / "sources.json")
    added = registry.add("Dataset", root, "folder")

    registry.delete(added["id"])

    assert registry.list() == []
    with pytest.raises(KeyError):
        registry.get(added["id"])
    with pytest.raises(KeyError):
        registry.delete(added["id"])


def test_registry_duplicate_within_a_second_instance_is_rejected(tmp_path, tone_factory):
    root = tmp_path / "dataset"
    root.mkdir()
    tone_factory("source.wav", 300).replace(root / "sample.wav")
    path = tmp_path / "sources.json"
    worker_a = DataSourceRegistry(path)
    worker_b = DataSourceRegistry(path)
    worker_a.add("Dataset", root, "folder")

    fresh = DataSourceRegistry(path)
    with pytest.raises(ValueError, match="already registered"):
        fresh.add("Duplicate", root, "folder")
    assert worker_b.list() == fresh.list()


def legacy_catalog(*entries):
    from sa_app.data_sources import DataSourceCatalog

    return DataSourceCatalog(
        schemaVersion=1,
        sources=entries,
    ).model_dump()


def test_registry_migrates_in_place_legacy_json_to_sqlite(tmp_path):
    from sa_app.data_sources import DataSourceRecord

    path = tmp_path / "sources.json"
    record = DataSourceRecord(
        id="legacy-1",
        name="Old",
        path=str(tmp_path / "old"),
        sourceType="folder",
        enabled=True,
        updatedAt="2026-01-01T00:00:00Z",
        stats={},
    )
    path.write_text(json.dumps(legacy_catalog(record), ensure_ascii=False), encoding="utf-8")

    registry = DataSourceRegistry(path)

    assert registry.list()[0]["id"] == "legacy-1"
    assert registry.warning is None
    assert (tmp_path / "sources.json.migrated").is_file()
    with path.open("rb") as handle:
        assert handle.read(16) == b"SQLite format 3\x00"


def test_registry_migrates_legacy_sibling_json_into_sqlite(tmp_path, tone_factory):
    from sa_app.data_sources import DataSourceRecord

    root = tmp_path / "dataset"
    root.mkdir()
    tone_factory("source.wav", 300).replace(root / "sample.wav")
    sibling = tmp_path / "sources.json"
    sibling.write_text(
        json.dumps(
            legacy_catalog(
                DataSourceRecord(
                    id="legacy-1",
                    name="Old",
                    path=str(root.resolve()),
                    sourceType="folder",
                    enabled=True,
                    updatedAt="2026-01-01T00:00:00Z",
                    stats={},
                )
            ),
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    registry = DataSourceRegistry(tmp_path / "sources.db")

    assert registry.list()[0]["id"] == "legacy-1"
    assert registry.list()[0]["stats"] == {}
    assert (tmp_path / "sources.json.migrated").is_file()
    assert not (tmp_path / "sources.json").exists()


def test_registry_migrates_bare_list_legacy_json(tmp_path):
    path = tmp_path / "sources.json"
    import sqlite3 as sqlite3_module

    path.write_text("[]", encoding="utf-8")
    registry = DataSourceRegistry(path)

    assert registry.list() == []
    assert (tmp_path / "sources.json.migrated").is_file()
    assert (
        sqlite3_module.connect(path).execute("SELECT COUNT(*) FROM data_sources").fetchone()[0] == 0
    )


def test_registry_quarantines_corrupt_legacy_sibling(tmp_path, tone_factory):
    sibling = tmp_path / "sources.json"
    sibling.write_text("{broken", encoding="utf-8")

    registry = DataSourceRegistry(tmp_path / "sources.db")

    assert registry.list() == []
    assert registry.warning is not None
    assert len(list(tmp_path.glob("sources.json.*.corrupt"))) == 1
    root = tmp_path / "dataset"
    root.mkdir()
    tone_factory("source.wav", 300).replace(root / "sample.wav")
    assert registry.add("Dataset", root, "folder")["id"]


def test_registry_never_quarantines_sqlite_sibling(tmp_path, tone_factory):
    import sqlite3 as sqlite3_module

    stale = tmp_path / "sources.json"
    connection = sqlite3_module.connect(stale)
    connection.execute("CREATE TABLE t (x INTEGER)")

    registry = DataSourceRegistry(tmp_path / "sources.db")

    assert registry.warning is None
    assert registry.list() == []
    assert stale.is_file()
    assert list(tmp_path.glob("sources.json.*.corrupt")) == []
    root = tmp_path / "dataset"
    root.mkdir()
    tone_factory("source.wav", 300).replace(root / "sample.wav")
    assert registry.add("Dataset", root, "folder")["id"]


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


def write_call(path, left_amplitude=0.8, right_amplitude=0.8, left_hz=190.0, right_hz=730.0):
    import numpy as np
    import soundfile as sf

    time = np.arange(8000, dtype=np.float32) / 16000
    left = left_amplitude * np.sin(2 * np.pi * left_hz * time)
    right = right_amplitude * np.sin(2 * np.pi * right_hz * time)
    sf.write(path, np.column_stack((left, right)).astype(np.float32), 16000)
    return path


def make_gsm_root(root, phones=("05550001122", "05550003344")):
    for index, phone in enumerate(phones):
        directory = root / phone
        directory.mkdir(parents=True)
        write_call(directory / f"call_{index}.wav")
    return root


def test_normalize_folder_layout_validates_requested_value():
    from sa_app.data_sources import normalize_folder_layout

    assert normalize_folder_layout(None) is None
    assert normalize_folder_layout("auto") == "auto"
    assert normalize_folder_layout(" GSM ") == "gsm"
    assert normalize_folder_layout("flat") == "flat"
    assert normalize_folder_layout("owner") == "owner"
    with pytest.raises(ValueError, match="folderLayout"):
        normalize_folder_layout("nested")


def test_detect_folder_layout_recommends_gsm_for_stereo_phone_folders(tmp_path):
    from sa_app.data_sources import detect_folder_layout

    root = make_gsm_root(tmp_path / "gsm")

    result = detect_folder_layout(root)

    assert result["layout"] == "gsm"
    assert result["checkedSubfolders"] == 2
    assert result["gsmLikeSubfolders"] == 2
    assert result["numericNamed"] == 2
    assert result["examples"]


def test_detect_folder_layout_recommends_flat_for_mono_speaker_folders(tmp_path, tone_factory):
    from sa_app.data_sources import detect_folder_layout

    root = tmp_path / "speakers"
    for speaker in ("ali", "veli"):
        directory = root / speaker
        directory.mkdir(parents=True)
        tone_factory(f"{speaker}.wav", 300).replace(directory / "sample.wav")

    result = detect_folder_layout(root)

    assert result["layout"] == "flat"
    assert result["gsmLikeSubfolders"] == 0


def test_detect_folder_layout_defaults_to_flat_without_checkable_audio(tmp_path):
    from sa_app.data_sources import detect_folder_layout

    empty = tmp_path / "empty"
    empty.mkdir()

    result = detect_folder_layout(empty)

    assert result["layout"] == "flat"
    assert result["checkedSubfolders"] == 0
    with pytest.raises(ValueError, match="does not exist"):
        detect_folder_layout(tmp_path / "missing")


def test_registry_add_resolves_auto_layout_and_persists_gsm_stats(tmp_path):
    from sa_app.data_sources import DataSourceRegistry

    gsm_root = make_gsm_root(tmp_path / "gsm")
    speaker_root = tmp_path / "speakers"
    speaker_root.mkdir()
    tone = speaker_root / "sample.wav"
    tone.write_bytes(b"a")

    registry = DataSourceRegistry(tmp_path / "sources.json")
    gsm_source = registry.add("GSM", gsm_root, "folder", folder_layout="auto")
    flat_source = registry.add("Flat", speaker_root, "folder")

    assert gsm_source["folderLayout"] == "gsm"
    assert gsm_source["stats"]["phoneCount"] == 2
    assert gsm_source["stats"]["speakerCount"] == 2
    assert flat_source["folderLayout"] == "flat"


def test_registry_update_changes_folder_layout_and_refreshes_stats(tmp_path, tone_factory):
    from sa_app.data_sources import DataSourceRegistry

    root = make_gsm_root(tmp_path / "mixed")
    registry = DataSourceRegistry(tmp_path / "sources.json")
    source = registry.add("Calls", root, "folder", folder_layout="flat")
    assert source["stats"].get("phoneCount") is None

    updated = registry.update(source["id"], folder_layout="gsm")

    assert updated["folderLayout"] == "gsm"
    assert updated["stats"]["phoneCount"] == 2
    with pytest.raises(ValueError, match="folderLayout"):
        registry.update(source["id"], folder_layout="bogus")


def test_registry_saves_clears_and_preserves_record_filters(tmp_path, tone_factory):
    from sa_app.record_filters import RecordFilters

    root = tmp_path / "dataset"
    root.mkdir()
    tone_factory("source.wav", 300).replace(root / "sample.wav")
    registry = DataSourceRegistry(tmp_path / "sources.json")
    source = registry.add("Dataset", root, "folder")
    assert source["recordFilters"] is None

    registry.set_record_filters(
        source["id"], RecordFilters(minDurationSeconds=2.0, cropOrigin="tail")
    )

    stored = registry.get(source["id"])
    assert stored["recordFilters"] == {
        "minDurationSeconds": 2.0,
        "minSizeBytes": None,
        "maxDurationSeconds": None,
        "overDurationPolicy": None,
        "cropOrigin": "tail",
        "cropSeconds": None,
    }
    # A later update (e.g. a rename) keeps the quick set.
    registry.update(source["id"], name="Renamed")
    assert registry.get(source["id"])["recordFilters"]["minDurationSeconds"] == 2.0

    registry.set_record_filters(source["id"], None)
    assert registry.get(source["id"])["recordFilters"] is None
    with pytest.raises(KeyError):
        registry.set_record_filters("missing", None)


def test_registry_migrates_a_database_without_record_filters_column(tmp_path):
    import sqlite3

    from sa_app.record_filters import RecordFilters

    path = tmp_path / "sources.db"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE data_sources (
            id TEXT PRIMARY KEY NOT NULL,
            name TEXT NOT NULL,
            path TEXT NOT NULL UNIQUE,
            source_type TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL,
            stats TEXT NOT NULL,
            speaker_id_pattern TEXT,
            folder_layout TEXT
        );
        """
    )
    connection.execute(
        """INSERT INTO data_sources
           (id, name, path, source_type, enabled, updated_at, stats,
            speaker_id_pattern, folder_layout)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            "legacy",
            "Legacy",
            "/tmp/legacy",
            "folder",
            1,
            "2026-01-01T00:00:00+00:00",
            "{}",
            None,
            "flat",
        ),
    )
    connection.commit()
    connection.close()

    registry = DataSourceRegistry(path)
    legacy = registry.get("legacy")
    assert legacy["id"] == "legacy"
    assert legacy["recordFilters"] is None

    registry.set_record_filters("legacy", RecordFilters(minDurationSeconds=3.0))
    assert registry.get("legacy")["recordFilters"]["minDurationSeconds"] == 3.0
