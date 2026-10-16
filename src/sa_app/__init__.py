"""Host / control layer for SesAtlas.

`sa_app` composes the engines: it owns the FastAPI routes, the web UI assets, the
CLI, the benchmark runner, the data-source catalog, the service factory and the
configuration assembly. It is the only layer that may import every engine, and
engines never import it.

Routing and composition live under `sa_app.api` and `sa_app.orchestration`; the
engines themselves are `sa_speaker`, `sa_stt`, `sa_emotion` and `sa_tts`, all
built on `sa_core`.

This package also holds the distribution version marker (`__version__`), because
the host layer is the distribution's entry point.
"""

__version__ = "0.106.12"
