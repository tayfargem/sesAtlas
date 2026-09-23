"""Resource-budget detection and the thread environment it exports.

Detection paths are injected so cgroup v1/v2 handling is exercised without a
container runtime.
"""

from __future__ import annotations

import os
from pathlib import Path

from speaker_recognition.resources import (
    THREAD_ENV_VARS,
    apply_thread_budget,
    child_thread_env,
    detect_cpu_budget,
    detect_memory_budget_mb,
    detect_thread_budget,
)

# ---------------------------------------------------------------------------
# CPU budget.


def test_cpu_budget_falls_back_to_affinity_without_cgroup(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    assert (
        detect_cpu_budget(
            affinity_cpus=8, cpu_max_path=missing, cpu_quota_path=missing, cpu_period_path=missing
        )
        == 8
    )


def test_cpu_budget_honours_cgroup_v2_quota(tmp_path: Path) -> None:
    cpu_max = tmp_path / "cpu.max"
    cpu_max.write_text("200000 100000\n", encoding="utf-8")
    missing = tmp_path / "missing"
    assert (
        detect_cpu_budget(
            affinity_cpus=8, cpu_max_path=cpu_max, cpu_quota_path=missing, cpu_period_path=missing
        )
        == 2
    )


def test_cpu_budget_unlimited_cgroup_v2_uses_affinity(tmp_path: Path) -> None:
    cpu_max = tmp_path / "cpu.max"
    cpu_max.write_text("max 100000", encoding="utf-8")
    missing = tmp_path / "missing"
    assert (
        detect_cpu_budget(
            affinity_cpus=6, cpu_max_path=cpu_max, cpu_quota_path=missing, cpu_period_path=missing
        )
        == 6
    )


def test_cpu_budget_honours_cgroup_v1_quota(tmp_path: Path) -> None:
    quota = tmp_path / "cpu.cfs_quota_us"
    period = tmp_path / "cpu.cfs_period_us"
    quota.write_text("150000\n", encoding="utf-8")
    period.write_text("100000\n", encoding="utf-8")
    missing = tmp_path / "missing"
    assert (
        detect_cpu_budget(
            affinity_cpus=8, cpu_max_path=missing, cpu_quota_path=quota, cpu_period_path=period
        )
        == 2
    )


def test_cpu_budget_never_reports_zero(tmp_path: Path) -> None:
    cpu_max = tmp_path / "cpu.max"
    cpu_max.write_text("1000 100000\n", encoding="utf-8")
    missing = tmp_path / "missing"
    assert (
        detect_cpu_budget(
            affinity_cpus=8, cpu_max_path=cpu_max, cpu_quota_path=missing, cpu_period_path=missing
        )
        == 1
    )


def test_cpu_budget_is_at_least_one() -> None:
    assert detect_cpu_budget(affinity_cpus=1) >= 1


# ---------------------------------------------------------------------------
# Memory budget.


def test_memory_budget_reads_cgroup_v2(tmp_path: Path) -> None:
    memory_max = tmp_path / "memory.max"
    memory_max.write_text("268435456\n", encoding="utf-8")  # 256 MiB
    assert (
        detect_memory_budget_mb(memory_max_path=memory_max, memory_limit_path=tmp_path / "missing")
        == 256
    )


def test_memory_budget_max_means_unknown(tmp_path: Path) -> None:
    memory_max = tmp_path / "memory.max"
    memory_max.write_text("max", encoding="utf-8")
    assert (
        detect_memory_budget_mb(memory_max_path=memory_max, memory_limit_path=tmp_path / "missing")
        == 0
    )


def test_memory_budget_unlimited_v1_means_unknown(tmp_path: Path) -> None:
    limit = tmp_path / "memory.limit_in_bytes"
    limit.write_text("9223372036854771712\n", encoding="utf-8")
    assert (
        detect_memory_budget_mb(memory_max_path=tmp_path / "missing", memory_limit_path=limit) == 0
    )


# ---------------------------------------------------------------------------
# Thread budget.


def test_thread_budget_leaves_headroom_on_larger_hosts() -> None:
    assert detect_thread_budget(8) == 6  # headroom 2 above four CPUs
    assert detect_thread_budget(4) == 3  # headroom 1 at four CPUs or fewer


def test_thread_budget_is_at_least_one() -> None:
    assert detect_thread_budget(1) == 1


# ---------------------------------------------------------------------------
# Environment export.


def test_apply_thread_budget_exports_every_pool(monkeypatch) -> None:
    for name in THREAD_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    applied = apply_thread_budget(3)
    assert applied == {name: "3" for name in THREAD_ENV_VARS}
    assert {name: os.environ.get(name) for name in THREAD_ENV_VARS} == applied


def test_apply_thread_budget_never_downgrades_operator_value(monkeypatch) -> None:
    for name in THREAD_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OMP_NUM_THREADS", "7")
    applied = apply_thread_budget(2)
    assert "OMP_NUM_THREADS" not in applied
    assert os.environ.get("OMP_NUM_THREADS") == "7"
    assert applied["OPENBLAS_NUM_THREADS"] == "2"


def test_apply_thread_budget_overwrite_replaces_operator_value(monkeypatch) -> None:
    monkeypatch.setenv("MKL_NUM_THREADS", "7")
    applied = apply_thread_budget(2, overwrite=True)
    assert applied["MKL_NUM_THREADS"] == "2"
    assert os.environ.get("MKL_NUM_THREADS") == "2"


def test_apply_thread_budget_auto_detect_is_at_least_one(monkeypatch) -> None:
    for name in THREAD_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    applied = apply_thread_budget()
    assert all(int(value) >= 1 for value in applied.values())


# ---------------------------------------------------------------------------
# Inference-child overlay.


def test_child_thread_env_inherits_parent_when_auto() -> None:
    assert child_thread_env(None) == {}


def test_child_thread_env_enforces_explicit_budget() -> None:
    assert child_thread_env(4) == {name: "4" for name in THREAD_ENV_VARS}
