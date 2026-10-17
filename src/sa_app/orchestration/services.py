"""Host composition root: the application service graph.

`create_services` is what the API, the CLI, the web UI and the benchmarks all
call. It builds the speaker engine with `sa_speaker.create_speaker_engine` and
then adds the two things the speaker engine deliberately does not know about —
emotion analysis and speech-to-text — on top of it.

The end-to-end processing itself moved to `sa_speaker.speaker_engine`; the
`SpeakerPipeline` name is kept as an alias so the pre-split import path
resolves.
"""

from dataclasses import dataclass
from typing import cast

from sa_app.config.assembly import ApplicationConfig
from sa_app.orchestration import create_emotion_service
from sa_core.exceptions import SpeakerRecognitionError
from sa_emotion import EmotionAnalysisService
from sa_speaker.embedding.base import SpeakerEmbedder
from sa_speaker.enrollment import EnrollmentService
from sa_speaker.persistence import SpeakerRepository
from sa_speaker.search.base import SpeakerSearchBackend
from sa_speaker.speaker_engine import SpeakerEngine, create_speaker_engine
from sa_stt import TranscriptionService, create_transcription_service
from sa_tts import SynthesisService, create_synthesis_service


@dataclass(slots=True)
class ApplicationServices:
    config: ApplicationConfig
    repository: SpeakerRepository
    embedder: SpeakerEmbedder
    search: SpeakerSearchBackend
    pipeline: SpeakerEngine
    enrollment: EnrollmentService
    emotion: EmotionAnalysisService | None = None
    transcription: TranscriptionService | None = None
    synthesis: SynthesisService | None = None

    def close(self) -> None:
        self.repository.close()


def create_services(
    config: ApplicationConfig, *, rebuild_search_index_on_mismatch: bool = False
) -> ApplicationServices:
    """Build every service the application needs, including the speaker engine."""
    engine = create_speaker_engine(
        config, rebuild_search_index_on_mismatch=rebuild_search_index_on_mismatch
    )
    emotion = create_emotion_service(config) if config.emotion.enabled else None
    transcription = create_transcription_service(config.stt) if config.stt.enabled else None
    synthesis = create_synthesis_service(config.tts) if config.tts.enabled else None
    if engine.search is None or engine.enrollment is None:
        raise SpeakerRecognitionError(
            "create_speaker_engine must return an engine with a search backend and an "
            "enrollment service"
        )
    return ApplicationServices(
        # The engine's tree, not the caller's: create_speaker_engine derives
        # the effective settings (calibrated thresholds, the saturation the
        # search stage inherits from enrollment) as a new immutable tree, and
        # the runtime must carry exactly what it runs with. The derivation
        # preserves the concrete type; the engine's protocol-typed attribute
        # just cannot express it.
        config=cast(ApplicationConfig, engine.config),
        repository=engine.repository,
        embedder=engine.embedder,
        search=engine.search,
        pipeline=engine,
        enrollment=engine.enrollment,
        emotion=emotion,
        transcription=transcription,
        synthesis=synthesis,
    )
