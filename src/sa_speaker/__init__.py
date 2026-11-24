"""Speaker identity engine.

`sa_speaker` owns everything about *who* is speaking: embeddings, the catalog,
vector search, enrollment, identification and verification. It builds only on
`sa_core` and imports no other engine and no host layer, so it runs standalone
with numpy, soundfile and — for the real backends — the optional model runtimes
imported lazily inside their constructors.

The headless entry point is :class:`~sa_speaker.speaker_engine.SpeakerEngine`:

```python
from sa_speaker import SpeakerEngine, create_speaker_engine

engine = create_speaker_engine(config)          # config: SpeakerSettings
result = engine.process("call.wav")             # ProcessingResult
engine.enroll("SPK_001", ["a.wav", "b.wav"])    # EnrollmentResult
```

The host layer (`sa_app`) layers emotion, speech-to-text and the API on top of
the same engine; it does not re-implement any of it.
"""

from .calibration import apply_calibration, calibration_fingerprint, calibration_scope
from .channel_role import (
    ChannelRoleResult,
    detect_our_channel,
    load_reference_embeddings_from_dir,
    load_reference_embeddings_from_repository,
)
from .config import (
    ChannelRoleConfig,
    EmbeddingConfig,
    EnrollmentConfig,
    IdentificationConfig,
    SearchConfig,
    SpeakerManagementConfig,
    SpeakerSettings,
    VerificationConfig,
)
from .embedding import SpeakerEmbedder, create_embedder
from .enrollment import EnrollmentService
from .identification import SpeakerIdentifier, SpeakerVerifier
from .persistence import SpeakerRepository
from .search import create_search_backend
from .search.base import SpeakerSearchBackend
from .speaker_engine import SpeakerEngine, create_speaker_engine
from .types import (
    EnrollmentResult,
    ProcessingResult,
    SpeakerCandidate,
    SpeakerProfile,
    SpeakerReference,
    SpeakerResult,
    VerificationResult,
)

# The pre-split name of the processing class; kept so `SpeakerPipeline` keeps resolving.
SpeakerPipeline = SpeakerEngine

__all__ = [
    "ChannelRoleConfig",
    "ChannelRoleResult",
    "EmbeddingConfig",
    "EnrollmentConfig",
    "EnrollmentResult",
    "EnrollmentService",
    "IdentificationConfig",
    "ProcessingResult",
    "SearchConfig",
    "SpeakerCandidate",
    "SpeakerEmbedder",
    "SpeakerEngine",
    "SpeakerIdentifier",
    "SpeakerManagementConfig",
    "SpeakerPipeline",
    "SpeakerProfile",
    "SpeakerReference",
    "SpeakerRepository",
    "SpeakerResult",
    "SpeakerSearchBackend",
    "SpeakerSettings",
    "SpeakerVerifier",
    "VerificationConfig",
    "VerificationResult",
    "apply_calibration",
    "calibration_fingerprint",
    "calibration_scope",
    "create_embedder",
    "create_search_backend",
    "create_speaker_engine",
    "detect_our_channel",
    "load_reference_embeddings_from_dir",
    "load_reference_embeddings_from_repository",
]
