"""Catalog-mutation gating against running catalog-writer jobs.

Covers the owner decisions in ``docs/plans/multi-job-scheduling.md``: a
mutation proceeds when nothing catalog-writing is active, is refused while an
enrollment runs, and while a benchmark runs is refused unless the risk is
accepted — in which case the benchmark is paused at a checkpoint, the mutation
applied, and the benchmark resumed automatically.
"""

from __future__ import annotations

import threading

import pytest

from sa_app.api.catalog_gate import CatalogBusyError, CatalogGate
from sa_app.api.jobs import JobManager


def test_mutation_runs_when_no_writer_is_active():
    manager = JobManager()
    gate = CatalogGate(manager, maintenance_timeout_seconds=1)

    calls: list[str] = []
    assert gate.run(lambda: calls.append("merge") or "ok") == "ok"
    assert calls == ["merge"]


def test_mutation_refused_while_benchmark_runs_without_risk_acceptance():
    manager = JobManager()
    gate = CatalogGate(manager)
    manager.begin("benchmark", 1)

    with pytest.raises(CatalogBusyError) as caught:
        gate.run(lambda: None)

    assert caught.value.code == "BENCHMARK_ACTIVE"
    assert "acceptBenchmarkRisk" in str(caught.value)
    manager.finish()


def test_mutation_refused_while_enrollment_runs_even_with_risk_acceptance():
    manager = JobManager()
    gate = CatalogGate(manager)
    manager.begin("enroll", 5)

    with pytest.raises(CatalogBusyError) as caught:
        gate.run(lambda: None, accept_benchmark_risk=True)

    assert caught.value.code == "CATALOG_BUSY"
    manager.finish()


def test_accepted_risk_pauses_the_benchmark_around_the_mutation():
    manager = JobManager()
    gate = CatalogGate(manager, maintenance_timeout_seconds=5)
    handle = manager.begin("benchmark", 1000, controllable=True)
    completed_iterations = 0
    observed_paused: list[bool] = []
    counts_at_mutation: list[int] = []
    stop_worker = threading.Event()

    def worker() -> None:
        nonlocal completed_iterations
        while not stop_worker.is_set():
            handle.checkpoint()
            completed_iterations += 1
            handle.advance()

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    def mutate() -> str:
        # The benchmark must be parked at a checkpoint while this runs.
        observed_paused.append(handle.snapshot()["paused"])
        assert handle.wait_yielded(timeout=5) is True
        counts_at_mutation.append(completed_iterations)
        return "merged"

    assert gate.run(mutate, accept_benchmark_risk=True) == "merged"
    assert observed_paused == [True]
    assert counts_at_mutation[0] > 0, "the benchmark must have progressed before the pause"

    # The benchmark resumed and kept counting items after the mutation.
    stop_worker.set()
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert completed_iterations > counts_at_mutation[0]
    manager.finish(handle.job_id)
    assert handle.snapshot()["state"] == "completed"


def test_mutation_times_out_when_the_benchmark_never_parks():
    manager = JobManager()
    gate = CatalogGate(manager, maintenance_timeout_seconds=0.1)
    # Controllable benchmark whose owning thread never reaches a checkpoint.
    handle = manager.begin("benchmark", 10, controllable=True)

    with pytest.raises(CatalogBusyError, match="did not reach"):
        gate.run(lambda: None, accept_benchmark_risk=True)

    # The gate's cleanup resumed the job; nothing was mutated.
    assert handle.snapshot()["state"] == "running"
    manager.finish(handle.job_id)


def test_mutation_serializes_against_another_mutation():
    manager = JobManager()
    gate = CatalogGate(manager, maintenance_timeout_seconds=1)
    order: list[str] = []
    started = threading.Event()
    release = threading.Event()

    def slow_mutation() -> str:
        order.append("first:start")
        started.set()
        release.wait(timeout=5)
        order.append("first:end")
        return "first"

    def fast_mutation() -> str:
        order.append("second")
        return "second"

    slow = threading.Thread(target=gate.run, args=(slow_mutation,), daemon=True)
    slow.start()
    assert started.wait(timeout=5), "slow mutation must enter the gate first"
    fast = threading.Thread(target=gate.run, args=(fast_mutation,), daemon=True)
    fast.start()
    release.set()
    slow.join(timeout=5)
    fast.join(timeout=5)
    # The second mutation can only run once the first has left the gate.
    assert order == ["first:start", "first:end", "second"]
