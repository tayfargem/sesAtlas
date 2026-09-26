"""Compatibility shim: this module now lives in :mod:`sa_app.resources`."""

from sa_app.resources import (
    CGROUP_V1_CPU_PERIOD,
    CGROUP_V1_CPU_QUOTA,
    CGROUP_V1_MEMORY_LIMIT,
    CGROUP_V2_CPU_MAX,
    CGROUP_V2_MEMORY_MAX,
    THREAD_ENV_VARS,
    apply_thread_budget,
    child_thread_env,
    detect_cpu_budget,
    detect_memory_budget_mb,
    detect_thread_budget,
)

__all__ = [
    "CGROUP_V1_CPU_PERIOD",
    "CGROUP_V1_CPU_QUOTA",
    "CGROUP_V1_MEMORY_LIMIT",
    "CGROUP_V2_CPU_MAX",
    "CGROUP_V2_MEMORY_MAX",
    "THREAD_ENV_VARS",
    "apply_thread_budget",
    "child_thread_env",
    "detect_cpu_budget",
    "detect_memory_budget_mb",
    "detect_thread_budget",
]
