from speaker_recognition.data_sources import DataSourceRegistry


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
