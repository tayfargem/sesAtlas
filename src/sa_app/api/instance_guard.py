"""Single-instance lease over the API's durable data directory.

The architecture fixes a single Uvicorn worker (in-process job manager, warm
inference pool, playback store), but nothing used to detect a second process
running against the same data directory — and every worker runs
``JobStore.fail_orphans`` at startup, so a second process marks the live
instance's running jobs as failed while they execute. This module makes the
documented limit enforceable: the first process claims a small JSON file next
to the job store, and a later process refuses to start until the claim's
owner is gone.

Caveat: process identity is the OS pid, so an operating system that reuses
the pid of a crashed instance for an unrelated live process can make a stale
claim look alive. The guard fails closed (refuses startup) in that case;
deleting the claim file is the documented escape.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def process_alive(pid: int) -> bool:
    """Return whether ``pid`` names a running process.

    POSIX uses the signal-0 probe; Windows needs ``OpenProcess`` because
    ``os.kill`` there can only terminate. A process owned by another user
    reports alive (``PermissionError``) — visible, not killable.
    """
    if pid <= 0:
        return False
    if sys.platform == "win32":
        return _windows_process_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _windows_process_alive(pid: int) -> bool:
    import ctypes

    process_query_limited_information = 0x1000
    still_active = 259
    windll = getattr(ctypes, "windll", None)
    if windll is None:  # pragma: no cover - non-Windows never reaches here
        return False
    kernel32 = getattr(windll, "kernel32", None)
    if kernel32 is None:  # pragma: no cover
        return False
    handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
    if not handle:
        return False
    try:
        exit_code = ctypes.c_ulong()
        if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return int(exit_code.value) == still_active
        return True
    finally:
        kernel32.CloseHandle(handle)


class InstanceGuard:
    """Claim-and-release lease file guarding one data directory."""

    # Bounded retries for the claim race; a healthy system resolves in one.
    _CLAIM_ATTEMPTS = 5

    def __init__(self, path: Path) -> None:
        self._path = path
        self._acquired = False

    def acquire(self) -> None:
        """Claim the data directory or refuse to run.

        Re-entering from the same process is allowed (tests, module import),
        a stale claim from a dead process is reclaimed, and a claim held by a
        live process raises with the operator's remediation options.

        The claim is taken with an exclusive create, so of two processes
        starting at the same moment exactly one wins; reclaiming a stale
        claim goes through an atomic replace followed by a re-read that must
        still name this process.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)
        claim = json.dumps({"pid": os.getpid()})
        for _ in range(self._CLAIM_ATTEMPTS):
            try:
                descriptor = os.open(
                    self._path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644
                )
            except FileExistsError:
                owner = self._owner_pid()
                if owner is not None and owner != os.getpid() and process_alive(owner):
                    raise RuntimeError(
                        f"Another SesAtlas API process (PID {owner}) is already using the data "
                        f"directory '{self._path.parent}' (claim file: {self._path.name}). The "
                        "API is single-process by design: the job manager, the warm inference "
                        "pool and the playback store are in-process state, and a second process "
                        "would corrupt durable job tracking. Stop the other instance, give this "
                        "one a separate paths.database, or (after verifying the PID is stale) "
                        "delete the claim file."
                    ) from None
                if owner == os.getpid():
                    self._acquired = True
                    return
                # Stale claim from a dead (or unknown) owner: replace it
                # atomically, then confirm the file still names this process —
                # another starter may have won the replace in the meantime.
                temp = self._path.with_name(f"{self._path.name}.{os.getpid()}.reclaim")
                temp.write_text(claim, encoding="utf-8")
                temp.replace(self._path)
                if self._owner_pid() == os.getpid():
                    self._acquired = True
                    return
                continue
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(claim)
            self._acquired = True
            return
        raise RuntimeError(
            f"Could not claim the data directory '{self._path.parent}' (claim file: "
            f"{self._path.name}): the claim kept changing hands. Retry startup, or "
            "delete the claim file after verifying no other SesAtlas API process "
            "is running."
        )

    def release(self) -> None:
        """Drop the claim when it is still ours; safe to call more than once."""
        if not self._acquired:
            return
        if self._owner_pid() == os.getpid():
            self._path.unlink(missing_ok=True)
        self._acquired = False

    def _owner_pid(self) -> int | None:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        pid = data.get("pid") if isinstance(data, dict) else None
        return pid if isinstance(pid, int) else None
