"""Host / control layer for SesAtlas.

`sa_app` composes the engines: it owns the FastAPI routes, the web UI assets, the
CLI, the benchmark runner, the data-source catalog, the service factory and the
configuration assembly. It is the only layer that may import every engine, and
engines never import it. Routing and composition live under `sa_app.orchestration`
and `sa_app.streaming`; the engines themselves are `sa_speaker`, `sa_stt`,
`sa_emotion` and (once implemented) `sa_tts`, all built on `sa_core`.
"""
