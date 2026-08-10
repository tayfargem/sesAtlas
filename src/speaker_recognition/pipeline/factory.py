from dataclasses import dataclass

from speaker_recognition.audio import AudioPreprocessor
from speaker_recognition.config.models import ApplicationConfig
from speaker_recognition.diarization import create_diarizer
from speaker_recognition.embedding import create_embedder
from speaker_recognition.embedding.base import SpeakerEmbedder
from speaker_recognition.enrollment import EnrollmentService
from speaker_recognition.identification import SpeakerIdentifier, SpeakerVerifier
from speaker_recognition.persistence import SpeakerRepository
from speaker_recognition.search import create_search_backend
from speaker_recognition.search.base import SpeakerSearchBackend
from speaker_recognition.vad import create_vad

from .speaker_pipeline import SpeakerPipeline


@dataclass(slots=True)
class ApplicationServices:
    config: ApplicationConfig
    repository: SpeakerRepository
    embedder: SpeakerEmbedder
    search: SpeakerSearchBackend
    pipeline: SpeakerPipeline
    enrollment: EnrollmentService

    def close(self) -> None:
        self.repository.close()


def create_services(
    config: ApplicationConfig, *, rebuild_search_index_on_mismatch: bool = False
) -> ApplicationServices:
    preprocessor = AudioPreprocessor(config.audio)
    repository = SpeakerRepository(config.paths.database)
    try:
        embedder = create_embedder(config.embedding, config.paths.models)
        search = create_search_backend(
            config,
            repository,
            embedder.model_key,
            embedder.dimension,
            rebuild_on_mismatch=rebuild_search_index_on_mismatch,
        )
        vad = create_vad(config.vad)
        diarizer = create_diarizer(config.diarization, config.paths.models)
        identifier = SpeakerIdentifier(
            search,
            config.identification,
            config.search.top_k,
            enabled=config.identification.enabled and config.search.enabled,
        )
        verifier = SpeakerVerifier(config.verification.similarity_threshold)
        pipeline = SpeakerPipeline(
            config, preprocessor, vad, diarizer, embedder, identifier, verifier, repository
        )
        enrollment = EnrollmentService(
            config.enrollment,
            preprocessor,
            vad,
            embedder,
            repository,
            search,
            config.paths.enrollment,
        )
        return ApplicationServices(config, repository, embedder, search, pipeline, enrollment)
    except Exception:
        repository.close()
        raise
