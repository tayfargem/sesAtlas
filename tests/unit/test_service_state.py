from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

from speaker_recognition.api.app import ServiceState
from speaker_recognition.config.models import ApplicationConfig

api_module = import_module("speaker_recognition.api.app")


def test_model_change_rebuilds_incompatible_search_index(monkeypatch):
    original = ApplicationConfig.model_validate(
        {"embedding": {"provider": "redimnet2", "model": "b2", "device": "cpu"}}
    )
    updated = original.model_copy(deep=True)
    updated.embedding.provider = "campplus"
    updated.embedding.model = "campplus_cn_common"

    previous = SimpleNamespace(close=Mock(), embedder=SimpleNamespace(model_key="redimnet2_b2"))
    replacement = SimpleNamespace(close=Mock(), embedder=SimpleNamespace(model_key="campplus"))
    calls: list[bool] = []

    def fake_create_services(config, *, rebuild_search_index_on_mismatch=False):
        assert config is updated
        calls.append(rebuild_search_index_on_mismatch)
        return replacement

    monkeypatch.setattr(api_module, "create_services", fake_create_services)
    state = ServiceState(original)
    state.services = previous

    assert state.apply(updated) is replacement
    assert calls == [True]
    previous.close.assert_called_once_with()
    assert state.services is replacement
    assert state.config is updated


def test_non_model_config_change_keeps_strict_index_policy(monkeypatch):
    original = ApplicationConfig.model_validate(
        {"embedding": {"provider": "campplus", "model": "campplus_cn_common"}}
    )
    updated = original.model_copy(deep=True)
    updated.identification.similarity_threshold = 0.8
    replacement = SimpleNamespace(close=Mock(), embedder=SimpleNamespace(model_key="campplus"))
    calls: list[bool] = []

    def fake_create_services(config, *, rebuild_search_index_on_mismatch=False):
        calls.append(rebuild_search_index_on_mismatch)
        return replacement

    monkeypatch.setattr(api_module, "create_services", fake_create_services)
    state = ServiceState(original)

    assert state.apply(updated) is replacement
    assert calls == [False]


def test_apply_defers_close_until_active_lease_finishes(monkeypatch):
    original = ApplicationConfig()
    updated = original.model_copy(deep=True)
    previous = SimpleNamespace(close=Mock(), embedder=SimpleNamespace(model_key="campplus"))
    replacement = SimpleNamespace(close=Mock(), embedder=SimpleNamespace(model_key="campplus"))
    monkeypatch.setattr(api_module, "create_services", lambda *args, **kwargs: replacement)
    state = ServiceState(original)
    state.services = previous

    with state.lease() as leased:
        assert leased is previous
        state.apply(updated)
        previous.close.assert_not_called()

    previous.close.assert_called_once_with()
