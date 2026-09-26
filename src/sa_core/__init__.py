"""Shared primitives for the SesAtlas voice engines.

`sa_core` owns the building blocks every engine needs and nothing else: audio
loading and preprocessing, the G.711 codec, the VAD and diarization interfaces
with their backends, the shared dataclasses and exceptions, the small runtime
utilities, and the configuration sections that describe shared resources.

Engines (`sa_speaker`, `sa_stt`, `sa_emotion`) and the host layer (`sa_app`) may
import `sa_core`; `sa_core` imports no other `sa_*` package. The boundary is
enforced by `tests/unit/test_architecture_boundaries.py`.
"""
