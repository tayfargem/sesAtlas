import shutil
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path

import numpy as np

from speaker_recognition.audio import AudioPreprocessor, load_audio
from speaker_recognition.config.models import EnrollmentConfig
from speaker_recognition.domain.models import EnrollmentResult
from speaker_recognition.embedding.base import SpeakerEmbedder
from speaker_recognition.exceptions import EnrollmentValidationError, NoSpeechDetectedError
from speaker_recognition.persistence import SpeakerRepository
from speaker_recognition.search.base import SpeakerSearchBackend
from speaker_recognition.vad.base import VoiceActivityDetector

from .aggregation import aggregate_embeddings


class EnrollmentService:
    def __init__(
        self,
        config: EnrollmentConfig,
        preprocessor: AudioPreprocessor,
        vad: VoiceActivityDetector,
        embedder: SpeakerEmbedder,
        repository: SpeakerRepository,
        search: SpeakerSearchBackend,
        audio_store: Path,
    ):
        self.config = config
        self.preprocessor = preprocessor
        self.vad = vad
        self.embedder = embedder
        self.repository = repository
        self.search = search
        self.audio_store = audio_store

    def enroll(
        self,
        speaker_id: str,
        files: Sequence[str | Path],
        display_name: str | None = None,
    ) -> EnrollmentResult:
        if not self.config.min_reference_count <= len(files) <= self.config.max_reference_count:
            raise EnrollmentValidationError(
                f"Enrollment requires {self.config.min_reference_count}-"
                f"{self.config.max_reference_count} references; received {len(files)}"
            )
        reference_embeddings: list[np.ndarray] = []
        sample_metadata: list[tuple[str, str | None, float]] = []
        for path_like in files:
            path = Path(path_like)
            audio = self.preprocessor.preprocess(load_audio(path))
            streams = self.preprocessor.streams(audio)
            if len(streams) != 1:
                raise EnrollmentValidationError(
                    "Enrollment audio resolved to multiple channels; provide mono audio "
                    "or use channel_mode=mono"
                )
            stream = streams[0]
            segments = self.vad.detect(stream)
            speech_seconds = sum(item.duration_seconds for item in segments)
            if speech_seconds < self.config.min_speech_seconds_per_reference:
                raise EnrollmentValidationError(
                    f"Reference '{path.name}' has {speech_seconds:.3f}s speech; "
                    f"minimum is {self.config.min_speech_seconds_per_reference:.3f}s"
                )
            embeddings: list[np.ndarray] = []
            weights: list[float] = []
            for segment in segments:
                start = max(0, round(segment.start_seconds * stream.sample_rate))
                end = min(stream.samples.size, round(segment.end_seconds * stream.sample_rate))
                if end <= start:
                    continue
                embeddings.append(
                    self.embedder.embed(stream.samples[start:end], stream.sample_rate)
                )
                weights.append((end - start) / stream.sample_rate)
            if not embeddings:
                raise NoSpeechDetectedError(f"No usable speech in '{path.name}'")
            reference_embeddings.append(aggregate_embeddings(embeddings, weights))
            file_hash = sha256(path.read_bytes()).hexdigest()
            sample_metadata.append((path.name, file_hash, speech_seconds))
        centroid = aggregate_embeddings(reference_embeddings)
        profile = self.repository.upsert_profile(
            speaker_id,
            display_name,
            self.embedder.model_key,
            centroid,
            len(files),
            sample_metadata,
        )
        if self.config.store_reference_audio:
            speaker_folder = sha256(speaker_id.encode("utf-8")).hexdigest()[:24]
            destination = self.audio_store / speaker_folder / self.embedder.model_key
            destination.mkdir(parents=True, exist_ok=True)
            for index, (path_like, (_, stored_hash, _)) in enumerate(
                zip(files, sample_metadata, strict=True), start=1
            ):
                source = Path(path_like)
                assert stored_hash is not None
                shutil.copy2(
                    source,
                    destination / f"{index:03d}_{stored_hash}{source.suffix.lower()}",
                )
        self.search.add_or_update(profile)
        if hasattr(self.search, "revision"):
            self.search.revision = self.repository.catalog_revision
            self.search.save()
        return EnrollmentResult(
            speaker_id=speaker_id,
            reference_count=len(files),
            embedding_model=self.embedder.model_key,
            dimension=centroid.size,
        )
