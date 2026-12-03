import json
import warnings
from pathlib import Path

import pytest
from config_factory import updated
from pydantic import ValidationError

from sa_app.cli.main import build_parser
from sa_app.config import load_config
from sa_app.config.assembly import ApplicationConfig
from sa_speaker.config import (
    IdentificationConfig,
    IdentificationMetricProfile,
    VerificationConfig,
    VerificationMetricProfile,
    _identification_profiles,
)


def test_all_shipped_configs_validate():
    for path in (
        "config/base.yaml",
        "config/application-docker.yaml",
        "config/application-callcenter.yaml",
    ):
        assert load_config(path).audio.target_sample_rate == 16000
    # former profiles via overrides
    overrides = [
        "app.mode=benchmark",
        "app.device=cpu",
        "paths.database=data/database/benchmark.db",
        "audio.prefer_channel_separation=false",
    ]
    assert load_config("config/base.yaml", overrides).audio.target_sample_rate == 16000


def test_audio_model_defaults_are_conservative():
    config = ApplicationConfig()
    assert config.audio.analysis_window_origin == "full"
    assert config.audio.analysis_window_seconds is None
    assert config.audio.mono_merge == "mean"
    assert config.audio.min_file_duration_seconds == 0.0
    assert config.audio.min_file_size_bytes == 0


def test_thread_budget_defaults_to_auto_detection():
    assert ApplicationConfig().api.thread_budget is None
    config = load_config("config/base.yaml")
    assert config.api.thread_budget is None
    config = updated(config, api={"thread_budget": 4})
    assert config.api.thread_budget == 4
    with pytest.raises(ValidationError):
        ApplicationConfig(api={"thread_budget": 0})


def test_base_yaml_ships_callcenter_skip_defaults():
    config = load_config("config/base.yaml")
    assert config.audio.min_file_duration_seconds == 60.0
    assert config.audio.min_file_size_bytes == 3145728
    assert config.audio.skip_policy == "skip"
    assert config.audio.analysis_window_origin == "full"


def test_callcenter_profile_keeps_split_channels_and_enables_channel_role():
    config = load_config("config/application-callcenter.yaml")
    assert config.audio.channel_mode == "split_channels"
    assert config.audio.prefer_channel_separation is True
    assert config.audio.analysis_window_origin == "tail"
    assert config.audio.analysis_window_seconds == 180.0
    assert config.audio.max_duration_seconds == 1800.0
    assert config.audio.over_duration_policy == "truncate"
    assert config.audio.min_file_duration_seconds == 60.0
    assert config.audio.min_file_size_bytes == 3145728
    assert config.channel_role.enabled is True
    assert config.channel_role.reference_speaker_id == "ROBOT"
    assert config.diarization.enabled is True
    assert config.diarization.min_speakers == 2
    assert config.diarization.max_speakers == 6


def test_channel_role_config_rejects_invalid_windowing():
    with pytest.raises(ValidationError):
        ApplicationConfig(channel_role={"window_seconds": 2.0, "window_hop_seconds": 3.0})
    with pytest.raises(ValidationError):
        ApplicationConfig(channel_role={"head_seconds": 2.0, "min_speech_seconds": 3.0})


def test_default_configuration_uses_campplus_with_automatic_device_selection():
    config = ApplicationConfig()

    assert config.embedding.provider == "campplus"
    assert config.embedding.model == "campplus_cn_common"
    assert config.embedding.device == "auto"
    assert config.stt.enabled is True
    assert config.stt.provider == "faster_whisper"
    assert config.stt.output_directory.as_posix() == "data/transcripts"
    assert config.api.allow_local_file_dialog is True
    assert config.api.allowed_data_roots == [Path("data")]


def test_primary_yaml_uses_campplus_with_automatic_device_selection():
    config = load_config("config/base.yaml")

    assert config.embedding.provider == "campplus"
    assert config.app.device == "auto"
    assert config.embedding.device == "auto"
    assert config.emotion.enabled is True
    assert config.emotion.model == "emotion2vec_plus_base"


def test_profile_deep_merge_preserves_base_nested_values():
    config = load_config(
        "config/base.yaml",
        [
            "app.device=cpu",
            "audio.channel_mode=auto",
            "embedding.provider=redimnet2",
            "embedding.model=b2",
            "search.backend=numpy",
        ],
    )

    assert config.search.metric == "hybrid"
    assert config.search.hybrid.cosine_weight == 0.8
    assert config.search.hybrid.hamming_weight == 0.2
    assert config.search.reference_top_k == 200


def test_benchmark_overrides_replicate_old_profile():
    overrides = [
        "app.mode=benchmark",
        "app.device=cpu",
        "paths.database=data/database/benchmark.db",
        "paths.index=data/indexes/benchmark.faiss",
        "audio.prefer_channel_separation=false",
        "audio.max_duration_seconds=25",
        "embedding.provider=redimnet2",
        "embedding.model=b2",
        "embedding.device=cpu",
        "emotion.enabled=false",
        "emotion.device=cpu",
        "search.backend=numpy",
        "search.metric=cosine",
        "search.on_mismatch=rebuild",
        "enrollment.aggregation=centroid",
        "enrollment.min_total_speech_seconds=2.0",
        "benchmark.enabled=true",
    ]
    config = load_config("config/base.yaml", overrides)
    assert config.app.mode == "benchmark"
    assert config.embedding.provider == "redimnet2"
    assert config.benchmark.enabled is True
    assert config.enrollment.min_total_speech_seconds == 2.0
    # comma-separated list sugar
    assert load_config("config/base.yaml", ["benchmark.models=a,b,c"]).benchmark.models == [
        "a",
        "b",
        "c",
    ]


def test_benchmark_turkish_inherits_benchmark_profile():
    config = load_config(
        "config/base.yaml",
        [
            "app.mode=benchmark",
            "app.device=cpu",
            "paths.database=data/database/benchmark-turkish.db",
            "paths.index=data/indexes/benchmark-turkish.faiss",
            "audio.prefer_channel_separation=false",
            "audio.max_duration_seconds=25",
            "embedding.provider=redimnet2",
            "embedding.model=b2",
            "emotion.enabled=false",
            "search.backend=numpy",
            "search.metric=cosine",
            "enrollment.aggregation=centroid",
            "enrollment.min_total_speech_seconds=3.0",
            "benchmark.enabled=true",
        ],
    )

    assert config.embedding.provider == "redimnet2"
    assert config.benchmark.enabled is True
    assert config.enrollment.min_total_speech_seconds == 3.0


def test_dotted_sugar_and_set_are_equivalent():
    from sa_app.cli.main import _collect_overrides, _extract_dotted_overrides

    parser = build_parser()
    filtered, dotted = _extract_dotted_overrides(
        [
            "--set",
            "app.mode=benchmark",
            "--app.device",
            "cpu",
            "--config=config/base.yaml",
            "enroll-batch",
            "--directory",
            "speakers",
            "--output=reports/x.json",
        ]
    )
    args = parser.parse_args(filtered)
    overrides = _collect_overrides(args, dotted)
    assert "app.mode=benchmark" in overrides
    assert "app.device=cpu" in overrides
    assert "--config=config/base.yaml" in filtered
    assert "--output=reports/x.json" in filtered
    assert args.config == "config/base.yaml"
    assert args.output == "reports/x.json"


def test_override_comma_list_and_overwrite():
    cfg = load_config("config/base.yaml", ["benchmark.models=fake_deterministic"])
    assert cfg.benchmark.models == ["fake_deterministic"]
    cfg2 = load_config("config/base.yaml", ["benchmark.models=a,b,c"])
    assert cfg2.benchmark.models == ["a", "b", "c"]
    cfg3 = load_config("config/base.yaml", ["audio.max_duration_seconds=25"])
    assert cfg3.audio.max_duration_seconds == 25


def test_parse_benchmark_scales_normalizes_and_guards():
    from sa_app.cli.main import _parse_scales

    assert _parse_scales("1,10,50") == [1, 10, 50]
    assert _parse_scales("1,  ,50") == [1, 50]
    with pytest.raises(SystemExit, match="non-empty"):
        _parse_scales(" , ")


def test_override_rejects_unknown_key():
    with pytest.raises(ValidationError):
        load_config("config/base.yaml", ["fiction.key=value"])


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
        ApplicationConfig.model_validate(
            {"vad": {"provider": "silero"}, "audio": {"target_sample_rate": 22050}}
        )


def test_firered_requires_16khz_sample_rate():
    with pytest.raises(ValidationError, match="must be 16000 when vad.provider is firered"):
        ApplicationConfig.model_validate(
            {"vad": {"provider": "firered"}, "audio": {"target_sample_rate": 8000}}
        )


def test_ten_requires_16khz_sample_rate():
    with pytest.raises(ValidationError, match="must be 16000 when vad.provider is firered or ten"):
        ApplicationConfig.model_validate(
            {"vad": {"provider": "ten"}, "audio": {"target_sample_rate": 8000}}
        )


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


@pytest.mark.parametrize("mode", ["centroid", "multi_reference", "sub_center"])
def test_enrollment_aggregation_modes(mode):
    config = ApplicationConfig.model_validate({"enrollment": {"aggregation": mode}})
    assert config.enrollment.aggregation == mode


def test_sub_center_defaults_are_exposed():
    config = ApplicationConfig()
    assert config.enrollment.max_sub_centers == 3
    assert config.enrollment.sub_center_split_threshold == 0.15


def test_sub_center_limits_are_validated():
    with pytest.raises(ValidationError):
        ApplicationConfig.model_validate({"enrollment": {"max_sub_centers": 0}})
    with pytest.raises(ValidationError):
        ApplicationConfig.model_validate({"enrollment": {"max_sub_centers": 9}})
    with pytest.raises(ValidationError):
        ApplicationConfig.model_validate({"enrollment": {"sub_center_split_threshold": -0.1}})
    with pytest.raises(ValidationError):
        ApplicationConfig.model_validate({"enrollment": {"sub_center_split_threshold": 1.5}})


def test_hard_filtering_defaults_are_off():
    config = ApplicationConfig()
    assert config.enrollment.hard_filtering is False
    assert config.enrollment.hard_filter_min_seconds == 120.0
    assert config.enrollment.hard_filter_tail_seconds == 60.0


def test_hard_filtering_rejects_min_below_tail():
    with pytest.raises(ValidationError, match="hard_filter_min_seconds"):
        ApplicationConfig.model_validate(
            {"enrollment": {"hard_filter_min_seconds": 30, "hard_filter_tail_seconds": 60}}
        )


def test_effective_audio_config_is_unchanged_when_hard_filtering_off():
    config = ApplicationConfig()
    assert config.enrollment.effective_audio_config(config.audio) is config.audio


def test_effective_audio_config_enforces_skip_and_tail_when_hard_filtering_on():
    config = ApplicationConfig.model_validate({"enrollment": {"hard_filtering": True}})
    effective = config.enrollment.effective_audio_config(config.audio)

    assert effective.min_file_duration_seconds == 120.0
    assert effective.analysis_window_origin == "tail"
    assert effective.analysis_window_seconds == 60.0
    # The shared pipeline config is never mutated.
    assert config.audio.min_file_duration_seconds == 0.0
    assert config.audio.analysis_window_origin == "full"
    assert config.audio.analysis_window_seconds is None


def test_effective_audio_config_never_shrinks_explicit_stricter_minimum():
    config = ApplicationConfig.model_validate(
        {
            "enrollment": {"hard_filtering": True, "hard_filter_min_seconds": 60.0},
            "audio": {"min_file_duration_seconds": 180.0},
        }
    )
    effective = config.enrollment.effective_audio_config(config.audio)
    assert effective.min_file_duration_seconds == 180.0
    assert effective.analysis_window_origin == "tail"
    assert effective.analysis_window_seconds == 60.0


def test_primary_yaml_ships_sub_center_defaults():
    config = load_config("config/base.yaml")
    assert config.enrollment.aggregation == "multi_reference"
    assert config.enrollment.max_sub_centers == 3
    assert config.enrollment.sub_center_split_threshold == 0.15


@pytest.mark.parametrize("backend", ["numpy", "faiss"])
def test_search_backend_variants(backend):
    config = ApplicationConfig.model_validate({"search": {"backend": backend}})
    assert config.search.backend == backend


@pytest.mark.parametrize("mode", ["mono", "split_channels", "auto"])
def test_channel_modes(mode):
    config = ApplicationConfig.model_validate({"audio": {"channel_mode": mode}})
    assert config.audio.channel_mode == mode


def test_gui_json_configuration_is_preferred_on_restart(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SPEAKER_CONFIG", raising=False)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/base.yaml").write_text("audio: {max_duration_seconds: 300}\n", encoding="utf-8")
    Path(".gui-local.json").write_text(
        json.dumps({"audio": {"max_duration_seconds": 900}}), encoding="utf-8"
    )
    assert load_config().audio.max_duration_seconds == 900


def test_saved_gui_state_with_l2_transform_still_loads(monkeypatch, tmp_path):
    """Regression for 0.128.2: dropping `search.l2_transform` from the schema made
    every `.gui-local.json` saved by an earlier version fail validation, so the app
    refused to start with `Extra inputs are not permitted`. Saved documents must keep
    loading whatever version wrote them."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SPEAKER_CONFIG", raising=False)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/base.yaml").write_text("audio: {max_duration_seconds: 300}\n", encoding="utf-8")
    Path(".gui-local.json").write_text(
        json.dumps({"search": {"metric": "hybrid", "l2_transform": "linear"}}), encoding="utf-8"
    )
    config = load_config()
    assert config.search.l2_transform == "linear"


def test_l2_transform_rejects_unknown_value():
    with pytest.raises(ValidationError):
        ApplicationConfig.model_validate({"search": {"l2_transform": "logarithmic"}})


def test_default_config_falls_back_to_the_source_checkout(monkeypatch, tmp_path):
    """Run from an arbitrary directory with no config/: the default resolves
    against the checkout root instead of failing to load."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SPEAKER_CONFIG", raising=False)
    config = load_config()
    assert config.audio.max_duration_seconds > 0


def test_cwd_config_wins_over_the_source_checkout_default(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SPEAKER_CONFIG", raising=False)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("config/base.yaml").write_text("audio: {max_duration_seconds: 301}\n", encoding="utf-8")
    assert load_config().audio.max_duration_seconds == 301


def test_tuned_cosine_profile_warns_it_is_shadowed_by_top_level_fields():
    """m1 regression guard: an explicitly tuned metric_profiles.cosine entry is
    ignored (cosine reads the top-level fields), so the load must say so
    instead of silently dropping the operator's tuning."""
    profiles = _identification_profiles()
    profiles["cosine"] = IdentificationMetricProfile(similarity_threshold=0.9)
    with pytest.warns(UserWarning, match="metric_profiles.cosine is ignored"):
        IdentificationConfig(metric_profiles=profiles)

    # An explicitly provided entry that agrees with the top-level fields, and
    # the untouched default (base.yaml does not set metric_profiles), stay
    # silent even though the default cosine entry diverges from base.yaml's
    # calibrated top-level threshold.
    agreeing = dict(profiles, cosine=IdentificationMetricProfile(similarity_threshold=0.70))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        IdentificationConfig(metric_profiles=agreeing)
        IdentificationConfig()


def test_tuned_cosine_verification_profile_warns_it_is_shadowed():
    profiles = {
        "cosine": VerificationMetricProfile(similarity_threshold=0.8),
        "l2": VerificationMetricProfile(similarity_threshold=0.52),
        "hamming": VerificationMetricProfile(similarity_threshold=0.685),
        "hybrid": VerificationMetricProfile(similarity_threshold=0.73),
    }
    with pytest.warns(UserWarning, match="verification.metric_profiles.cosine is ignored"):
        VerificationConfig(metric_profiles=profiles)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        VerificationConfig()


def test_assembled_config_trees_are_frozen():
    """The mutation debt is closed: an assembled tree cannot be written to.

    `state.apply` swaps whole trees atomically; nothing — not the engine
    factory, not calibration, not a test — may write into a tree someone else
    holds. Frozen models turn any attempted write into a loud ValidationError
    instead of a silently shared mutation.
    """
    import pytest as _pytest
    from pydantic import ValidationError

    from sa_app.config.assembly import ApplicationConfig

    config = ApplicationConfig()
    with _pytest.raises(ValidationError, match="frozen_instance"):
        config.search.metric = "cosine"
    with _pytest.raises(ValidationError, match="frozen_instance"):
        config.identification.similarity_threshold = 0.99
    # Derivation is the supported path: model_copy builds a new tree and the
    # original is untouched.
    derived = config.model_copy(
        update={"search": config.search.model_copy(update={"metric": "cosine"})}
    )
    assert derived.search.metric == "cosine"
    assert config.search.metric != "cosine"
