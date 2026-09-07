from pathlib import Path

import pytest
from pydantic import ValidationError

from speaker_recognition.config import load_config
from speaker_recognition.config.models import ApplicationConfig


def test_all_shipped_configs_validate():
    for path in (
        "config/application.yaml",
        "config/application-demo.yaml",
        "config/application-full.yaml",
        "config/application-benchmark.yaml",
        "config/application-benchmark-turkish.yaml",
        "config/application-ser-benchmark.yaml",
        "config/application-docker.yaml",
        "config/application-redimnet2-windows.yaml",
    ):
        assert load_config(path).audio.target_sample_rate == 16000


def test_default_configuration_uses_campplus_with_automatic_device_selection():
    config = ApplicationConfig()

    assert config.embedding.provider == "campplus"
    assert config.embedding.model == "campplus_cn_common"
    assert config.embedding.device == "auto"
    assert config.stt.enabled is False
    assert config.stt.provider == "faster_whisper"
    assert config.stt.output_directory.as_posix() == "data/transcripts"
    assert config.api.allow_local_file_dialog is False
    assert config.api.allowed_data_roots == [Path("data")]


def test_primary_yaml_uses_campplus_with_automatic_device_selection():
    config = load_config("config/application.yaml")

    assert config.embedding.provider == "campplus"
    assert config.app.device == "auto"
    assert config.embedding.device == "auto"
    assert config.emotion.enabled is True
    assert config.emotion.model == "emotion2vec_plus_base"


def test_profile_deep_merge_preserves_base_nested_values():
    config = load_config("config/application-redimnet2-windows.yaml")

    assert config.search.metric == "hybrid"
    assert config.search.hybrid.cosine_weight == 0.8
    assert config.search.hybrid.hamming_weight == 0.2
    assert config.search.reference_top_k == 200


def test_benchmark_turkish_inherits_benchmark_profile():
    config = load_config("config/application-benchmark-turkish.yaml")

    assert config.embedding.provider == "redimnet2"
    assert config.benchmark.enabled is True
    assert config.enrollment.min_total_speech_seconds == 3.0


def test_docker_paths_support_environment_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("SPEAKER_DATA_DIR", str(tmp_path / "runtime-data"))
    monkeypatch.setenv("SPEAKER_MODEL_DIR", str(tmp_path / "runtime-models"))

    config = load_config("config/application-docker.yaml")

    assert config.paths.database == tmp_path / "runtime-data" / "database" / "speakers.db"
    assert config.paths.models == tmp_path / "runtime-models"


def test_circular_configuration_inheritance_is_rejected(tmp_path):
    first = tmp_path / "first.yaml"
    second = tmp_path / "second.yaml"
    first.write_text("extends: second.yaml\n", encoding="utf-8")
    second.write_text("extends: first.yaml\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Circular configuration inheritance"):
        load_config(first)


def test_invalid_device_is_rejected():
    with pytest.raises(ValidationError):
        ApplicationConfig.model_validate({"embedding": {"device": "metal"}})


def test_silero_requires_supported_vad_sample_rate():
    with pytest.raises(ValidationError, match="8000 or 16000"):
        ApplicationConfig.model_validate({"audio": {"target_sample_rate": 22050}})


def test_vad_retry_thresholds_are_validated():
    with pytest.raises(ValidationError, match="retry_thresholds"):
        ApplicationConfig.model_validate({"vad": {"robustness": {"retry_thresholds": [1.1]}}})


def test_invalid_speaker_range_is_rejected():
    with pytest.raises(ValidationError):
        ApplicationConfig.model_validate({"diarization": {"min_speakers": 4, "max_speakers": 2}})


def test_invalid_enrollment_duration_range_is_rejected():
    with pytest.raises(ValidationError):
        ApplicationConfig.model_validate(
            {
                "enrollment": {
                    "min_total_speech_seconds": 301,
                    "max_total_speech_seconds": 300,
                }
            }
        )


@pytest.mark.parametrize("backend", ["numpy", "faiss"])
def test_search_backend_variants(backend):
    config = ApplicationConfig.model_validate({"search": {"backend": backend}})
    assert config.search.backend == backend


@pytest.mark.parametrize("mode", ["mono", "split_channels", "auto"])
def test_channel_modes(mode):
    config = ApplicationConfig.model_validate({"audio": {"channel_mode": mode}})
    assert config.audio.channel_mode == mode


def test_gui_configuration_is_preferred_on_restart(monkeypatch, tmp_path):
    config_directory = tmp_path / "config"
    config_directory.mkdir()
    (config_directory / "application.yaml").write_text(
        "audio: {max_duration_seconds: 300}\n", encoding="utf-8"
    )
    (config_directory / "application-gui.yaml").write_text(
        "audio: {max_duration_seconds: 900}\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SPEAKER_CONFIG", raising=False)

    assert load_config().audio.max_duration_seconds == 900
