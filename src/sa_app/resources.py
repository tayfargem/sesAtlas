"""Container-aware detection of the CPU and memory budgets available to the app.

``os.cpu_count()`` reports the *host*, not the container: Docker's ``--cpus`` /
``--cpuset-cpus`` limits surface only as a cgroup quota or a CPU affinity mask.
Deriving thread budgets from those signals means the run command no longer needs
a worker/thread argument that is only correct for one machine.

Detection helpers take injectable paths, so they stay unit-testable without a
container runtime. The only side effect in this module is
:func:`apply_thread_budget`, which exports the budget as environment variables
*before* NumPy/OpenBLAS initialize (see ``api/__init__.py``).
"""

from __future__ import annotations

import math
import os
from pathlib import Path

# cgroup v2 paths first, then the v1 fallbacks used by older runtimes.
CGROUP_V2_CPU_MAX = Path("/sys/fs/cgroup/cpu.max")
CGROUP_V1_CPU_QUOTA = Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us")
CGROUP_V1_CPU_PERIOD = Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us")
CGROUP_V2_MEMORY_MAX = Path("/sys/fs/cgroup/memory.max")
CGROUP_V1_MEMORY_LIMIT = Path("/sys/fs/cgroup/memory/memory.limit_in_bytes")

# cgroup v1 reports ~2**63 bytes when no limit is configured; treat as unlimited.
_UNLIMITED_BYTES = 1 << 40  # 1 TiB
_MIB = 1024 * 1024

# Native thread pools read these once, when the runtime initializes.
THREAD_ENV_VARS: tuple[str, ...] = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _to_int(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None


def _read_int(path: Path) -> int | None:
    text = _read_text(path)
    return None if text is None else _to_int(text)


def _affinity_cpus() -> int:
    """CPU affinity is the authoritative per-process limit when it exists."""
    get_affinity = getattr(os, "sched_getaffinity", None)
    if get_affinity is None:
        return os.cpu_count() or 1
    try:
        return len(get_affinity(0))
    except OSError:  # restricted sandboxes
        return os.cpu_count() or 1


def detect_cpu_budget(
    *,
    affinity_cpus: int | None = None,
    cpu_max_path: Path = CGROUP_V2_CPU_MAX,
    cpu_quota_path: Path = CGROUP_V1_CPU_QUOTA,
    cpu_period_path: Path = CGROUP_V1_CPU_PERIOD,
) -> int:
    """Return the CPUs this process may actually use (never below 1)."""
    cpus = max(1, affinity_cpus) if affinity_cpus is not None else _affinity_cpus()
    cpu_max = _read_text(cpu_max_path)
    if cpu_max is not None:  # cgroup v2: "<quota> <period>" or "max <period>"
        parts = cpu_max.split()
        if len(parts) == 2 and parts[0] != "max":
            quota, period = _to_int(parts[0]), _to_int(parts[1])
            if quota and period and quota > 0 and period > 0:
                return max(1, min(cpus, math.ceil(quota / period)))
        return cpus  # "max" (unlimited) or unreadable → affinity only
    quota = _read_int(cpu_quota_path)  # cgroup v1 fallback
    period = _read_int(cpu_period_path)
    if quota and period and quota > 0 and period > 0:
        return max(1, min(cpus, math.ceil(quota / period)))
    return cpus


def detect_memory_budget_mb(
    *,
    memory_max_path: Path = CGROUP_V2_MEMORY_MAX,
    memory_limit_path: Path = CGROUP_V1_MEMORY_LIMIT,
) -> int:
    """Return the container memory budget in MiB, or 0 when unlimited/unknown."""
    value = _read_text(memory_max_path)
    if value is not None:
        if value != "max":
            total = _to_int(value)
            if total and 0 < total < _UNLIMITED_BYTES:
                return total // _MIB
        return 0
    total = _read_int(memory_limit_path)  # cgroup v1 fallback
    if total and 0 < total < _UNLIMITED_BYTES:
        return total // _MIB
    return 0


def detect_thread_budget(cpu_budget: int | None = None, *, headroom: int | None = None) -> int:
    """Native thread ceiling for the process that performs the heavy work.

    One-shot jobs may run concurrently (bounded warm-worker pool), so several
    inference children can be busy at once; ``headroom`` keeps the API/event-
    loop process responsive while they work. Native libraries may oversubscribe
    the CPU budget when the pool is saturated — a documented tradeoff of the
    concurrent scheduling model (docs/plans/multi-job-scheduling.md).
    """
    cpu = max(1, cpu_budget) if cpu_budget else detect_cpu_budget()
    if headroom is None:
        headroom = 1 if cpu <= 4 else 2
    return max(1, cpu - headroom)


def apply_thread_budget(threads: int | None = None, *, overwrite: bool = False) -> dict[str, str]:
    """Export the thread budget as environment variables; return what was set.

    ``threads=None`` auto-detects the container budget. Values already present in
    the environment win unless ``overwrite`` is set, so an operator-supplied
    setting is never silently downgraded.
    """
    budget = str(max(1, threads)) if threads else str(detect_thread_budget())
    applied: dict[str, str] = {}
    for name in THREAD_ENV_VARS:
        if not overwrite and name in os.environ:
            continue
        os.environ[name] = budget
        applied[name] = budget
    return applied


def child_thread_env(thread_budget: int | None) -> dict[str, str]:
    """Env overlay for an inference child: enforce config, else inherit parent.

    Returning ``None``-config as an empty mapping keeps the parent's applied
    budget (auto-detected or operator-set) authoritative.
    """
    if thread_budget is None:
        return {}
    budget = str(max(1, thread_budget))
    return {name: budget for name in THREAD_ENV_VARS}
