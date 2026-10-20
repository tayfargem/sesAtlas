"""Status-code mapping for raw ``OSError``s reaching the API boundary.

Storage-level faults (disk full, read-only filesystem, ...) are the server's
problem and must surface as 503; path-shape errors from client input stay 422.
"""

from __future__ import annotations

import asyncio
import errno

from starlette.requests import Request

from sa_app.api.app import create_app


def _invoke(handler, exc):
    return asyncio.run(handler(Request({"type": "http", "method": "GET", "path": "/"}), exc))


def test_storage_os_errors_map_to_503_and_path_errors_to_422(demo_config):
    app = create_app(demo_config)
    handler = app.exception_handlers[OSError]

    disk_full = OSError(errno.ENOSPC, "No space left on device")
    read_only = OSError(errno.EROFS, "Read-only file system")
    missing = OSError(errno.ENOENT, "No such file or directory")
    not_a_dir = OSError(errno.ENOTDIR, "Not a directory")

    assert _invoke(handler, disk_full).status_code == 503
    assert _invoke(handler, read_only).status_code == 503
    assert _invoke(handler, missing).status_code == 422
    assert _invoke(handler, not_a_dir).status_code == 422
