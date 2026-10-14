"""Speech-synthesis engine.

This package owns the optional Turkish text-to-speech backend. The heavy model
runtime is `antalia-mini` (Antalia-2 Mini), an Apache-2.0 package that is imported
lazily only when synthesis actually runs, so importing `sa_tts` and building the
application work with the backend absent.

The engine is documented in `docs/engines/text-to-speech.md`: the model runs
inside the shared supervised subprocess inference executor, so a native crash
can never take down the API worker, and outputs are local artifacts labelled as
synthetic speech.

Like every engine, `sa_tts` may import only `sa_core`. It is covered by
`tests/unit/test_architecture_boundaries.py` and
`tests/unit/test_engine_import_isolation.py`, so the runtime added here cannot
quietly depend on the host layer or on a web framework.
"""

from .base import SynthesisResult, TurkishTTSEngine
from .config import TTSConfig
from .factory import create_synthesis_service
from .service import SynthesisService

__all__ = [
    "SynthesisResult",
    "SynthesisService",
    "TTSConfig",
    "TurkishTTSEngine",
    "create_synthesis_service",
]
