import importlib.util
from pathlib import Path


def load_catalog():
    script_path = Path(__file__).parents[2] / "scripts" / "model_catalog.py"
    spec = importlib.util.spec_from_file_location("model_catalog", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_catalog_lists_distinct_providers_with_revisions():
    catalog = load_catalog()
    assert len(catalog.MODEL_PROVIDERS) == len(set(catalog.MODEL_PROVIDERS))
    assert set(catalog.MODEL_PROVIDERS) == set(catalog.DEFAULT_REVISIONS)
    for provider in catalog.MODEL_PROVIDERS:
        assert catalog.DEFAULT_REVISIONS[provider], f"{provider} lacks a default revision"


def test_ser_group_only_contains_known_providers():
    catalog = load_catalog()
    assert len(catalog.SER_PROVIDERS) == 2
    assert set(catalog.SER_PROVIDERS) <= set(catalog.MODEL_PROVIDERS)
    assert all(name.startswith("emotion2vec_plus_") for name in catalog.SER_PROVIDERS)


def test_tts_group_only_contains_known_providers():
    catalog = load_catalog()
    assert catalog.TTS_PROVIDERS == ("antalia_mini",)
    assert set(catalog.TTS_PROVIDERS) <= set(catalog.MODEL_PROVIDERS)
    # TTS must stay out of the default and SER groups.
    assert "antalia_mini" not in catalog.SER_PROVIDERS
