from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sa_app.api.app import ServiceState
from sa_app.config.assembly import ApplicationConfig

api_module = import_module("sa_app.api.app")


def test_model_change_rebuilds_incompatible_search_index(monkeypatch):
    original = ApplicationConfig.model_validate(
        {"embedding": {"provider": "redimnet2", "model": "b2", "device": "cpu"}}
    )
    updated = original.model_copy(
        update={
            "embedding": original.embedding.model_copy(
                update={"provider": "campplus", "model": "campplus_cn_common"}
            )
        }
    )

    previous = SimpleNamespace(close=Mock(), embedder=SimpleNamespace(model_key="redimnet2_b2"))
    replacement = SimpleNamespace(
        close=Mock(), embedder=SimpleNamespace(model_key="campplus"), config=updated
    )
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
    # The state adopts the replacement's effective tree (the one the runtime
    # actually runs with), not the submitted object.
    assert state.config is updated


def test_non_model_config_change_keeps_strict_index_policy(monkeypatch):
    original = ApplicationConfig.model_validate(
        {"embedding": {"provider": "campplus", "model": "campplus_cn_common"}}
    )
    updated = original.model_copy(
        update={
            "identification": original.identification.model_copy(
                update={"similarity_threshold": 0.8}
            )
        }
    )
    replacement = SimpleNamespace(
        close=Mock(), embedder=SimpleNamespace(model_key="campplus"), config=updated
    )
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
    replacement = SimpleNamespace(
        close=Mock(), embedder=SimpleNamespace(model_key="campplus"), config=updated
    )
    monkeypatch.setattr(api_module, "create_services", lambda *args, **kwargs: replacement)
    state = ServiceState(original)
    state.services = previous

    with state.lease() as leased:
        assert leased is previous
        state.apply(updated)
        previous.close.assert_not_called()

    previous.close.assert_called_once_with()


def test_get_records_failure_and_raises_then_recovers(monkeypatch):
    state = ServiceState(ApplicationConfig())
    attempts: list[int] = []
    sentinel = SimpleNamespace(close=Mock(), config=ApplicationConfig())

    def flaky(config, **kwargs):  # type: ignore[no-untyped-def]
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("model load failed")
        return sentinel

    monkeypatch.setattr(api_module, "create_services", flaky)
    with pytest.raises(RuntimeError, match="model load failed"):
        state.get()
    assert state.error == "model load failed"

    # The next caller retries construction instead of caching the failure.
    assert state.get() is sentinel
    assert state.error is None


def test_close_with_active_lease_defers_until_the_lease_ends():
    state = ServiceState(ApplicationConfig())
    previous = SimpleNamespace(close=Mock(), embedder=SimpleNamespace(model_key="campplus"))
    state.services = previous

    with state.lease():
        state.close()
        previous.close.assert_not_called()
        assert state.services is None

    previous.close.assert_called_once_with()


def test_lease_registers_before_apply_can_close_the_runtime(monkeypatch):
    """An apply() landing between the runtime lookup and the active-count
    increment must not close the runtime the lease is about to hand out.

    `lease()` used to read the runtime outside the lock; the paused `get()`
    below reproduces exactly that scheduler interleaving deterministically.
    """
    import threading

    original = ApplicationConfig()
    updated = original.model_copy(deep=True)
    previous = SimpleNamespace(close=Mock(), embedder=SimpleNamespace(model_key="k"))
    replacement = SimpleNamespace(
        close=Mock(), embedder=SimpleNamespace(model_key="k"), config=updated
    )
    monkeypatch.setattr(api_module, "create_services", lambda *args, **kwargs: replacement)
    state = ServiceState(original)
    state.services = previous

    lookup_done = threading.Event()
    release_lookup = threading.Event()
    real_get = ServiceState.get

    def pausing_get(self_state):  # type: ignore[no-untyped-def]
        runtime = real_get(self_state)
        lookup_done.set()
        release_lookup.wait(timeout=10)
        return runtime

    monkeypatch.setattr(ServiceState, "get", pausing_get)

    lease_active = threading.Event()
    lease_released = threading.Event()
    outcome: dict[str, object] = {}

    def hold_lease() -> None:
        with state.lease() as runtime:
            outcome["runtime"] = runtime
            lease_active.set()
            lease_released.wait(timeout=10)

    holder = threading.Thread(target=hold_lease)
    holder.start()
    assert lookup_done.wait(timeout=10)
    # The config apply races the lease's active-count registration.
    applier = threading.Thread(target=lambda: state.apply(updated))
    applier.start()
    release_lookup.set()
    assert lease_active.wait(timeout=10)
    applier.join(timeout=10)

    previous.close.assert_not_called()
    assert outcome["runtime"] is previous

    lease_released.set()
    holder.join(timeout=10)
    previous.close.assert_called_once_with()
