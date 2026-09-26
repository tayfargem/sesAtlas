"""SesAtlas package shim during the engine split.

The implementation now lives in the `sa_*` packages: `sa_core` holds the shared
primitives (audio, VAD, diarization, utilities, exceptions and the shared
configuration sections) and the remaining engines and the host layer follow in
the later split phases. This package stays import-compatible for the 0.5x line
and holds nothing but re-exports; it is removed once the last consumer is
re-pointed.
"""

__version__ = "0.63.2"
