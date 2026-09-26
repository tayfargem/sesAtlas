"""Speech synthesis engine (reserved slot; no implementation yet).

This package is a deliberate hole in the engine layout, not an oversight. The
split gives speech synthesis a home of its own so that `sa_app` never has to
grow a TTS branch, and so the boundary rules already apply to it from day one.
Only the typed configuration section exists so operators can see and validate
the contract before any runtime exists.

The design that will be implemented here is
[`docs/plans/tts.md`](../docs/plans/tts.md): one supervised child process per
request, a dedicated Python environment for the heavy synthesis runtime, and
local artifacts only. That work is a separate feature phase; nothing in this
package synthesizes audio yet, and no route exposes it.

Like every engine, `sa_tts` may import only `sa_core`. It is already covered by
`tests/unit/test_architecture_boundaries.py` and
`tests/unit/test_engine_import_isolation.py`, so the first runtime added here
cannot quietly depend on the host layer or on a web framework.
"""

from .config import TTSConfig

__all__ = ["TTSConfig"]
