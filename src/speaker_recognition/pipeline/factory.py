from dataclasses import dataclass

from speaker_recognition.audio import AudioPreprocessor
from speaker_recognition.calibration import apply_calibration
from speaker_recognition.config.models import ApplicationConfig
from speaker_recognition.diarization import create_diarizer
from speaker_recognition.embedding import create_embedder
from speaker_recognition.embedding.base import SpeakerEmbedder
from speaker_recognition.emotion import EmotionAnalysisService, create_emotion_service
from speaker_recognition.enrollment import EnrollmentService
from speaker_recognition.enrollment.service import ensure_profile_sub_centers
from speaker_recognition.identification import SpeakerIdentifier, SpeakerVerifier
from speaker_recognition.persistence import SpeakerRepository
from speaker_recognition.search import create_search_backend
from speaker_recognition.search.base import SpeakerSearchBackend
from speaker_recognition.stt import TranscriptionService, create_transcription_service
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
    emotion: EmotionAnalysisService | None = None
    transcription: TranscriptionService | None = None

    def close(self) -> None:
        self.repository.close()


def create_services(
    config: ApplicationConfig, *, rebuild_search_index_on_mismatch: bool = False
) -> ApplicationServices:
    preprocessor = AudioPreprocessor(config.audio)
    enrollment_preprocessor = AudioPreprocessor(
        config.enrollment.effective_audio_config(config.audio)
    )
    registration_preprocessor = (
        AudioPreprocessor(config.enrollment.registration_audio_config(config.audio))
        if config.enrollment.register_recordings_split
        else None
    )
    repository = SpeakerRepository(config.paths.database)
    try:
        embedder = create_embedder(config.embedding, config.paths.models)
        apply_calibration(config, embedder.model_key)
        # Matching-time reference weighting must follow the enrollment saturation
        # knob so both stages agree on what "long enough" means.
        config.search.duration_saturation_seconds = config.enrollment.duration_saturation_seconds
        if config.enrollment.aggregation == "sub_center":
            ensure_profile_sub_centers(
                repository,
                embedder.model_key,
                max_sub_centers=config.enrollment.max_sub_centers,
                split_threshold=config.enrollment.sub_center_split_threshold,
            )
        else:
            repository.clear_sub_centers(embedder.model_key)
        search = create_search_backend(
            config,
            repository,
            embedder.model_key,
            embedder.dimension,
            profile_mode=config.enrollment.aggregation,
            rebuild_on_mismatch=rebuild_search_index_on_mismatch,
        )
        vad = create_vad(config.vad)
        diarizer = create_diarizer(config.diarization, config.paths.models)
        identifier = SpeakerIdentifier(
            search,
            config.identification,
            config.search.top_k,
            enabled=config.identification.enabled and config.search.enabled,
            default_metric=config.search.metric,
        )
        verifier = SpeakerVerifier(
            config.verification,
            config.search,
            default_metric=config.search.metric,
        )
        pipeline = SpeakerPipeline(
            config, preprocessor, vad, diarizer, embedder, identifier, verifier, repository
        )
        enrollment = EnrollmentService(
            config.enrollment,
            enrollment_preprocessor,
            vad,
            embedder,
            repository,
            search,
            config.paths.enrollment,
            config.embedding,
            config,
            diarizer=diarizer,
            registration_preprocessor=registration_preprocessor,
        )
        emotion = create_emotion_service(config) if config.emotion.enabled else None
        transcription = create_transcription_service(config.stt) if config.stt.enabled else None
        return ApplicationServices(
            config, repository, embedder, search, pipeline, enrollment, emotion, transcription
        )
    except Exception:
        repository.close()
        raise
