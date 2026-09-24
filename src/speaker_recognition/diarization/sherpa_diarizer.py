import threading
from pathlib import Path
from typing import Any

from speaker_recognition.config.models import DiarizationConfig
from speaker_recognition.domain.models import AudioStream, DiarizedSegment
from speaker_recognition.exceptions import DiarizationError, ModelUnavailableError
from speaker_recognition.utils.model_manifest import verify_model_cache

from .base import SpeakerDiarizer


class SherpaOnnxDiarizer(SpeakerDiarizer):
    def __init__(self, config: DiarizationConfig, models_dir: Path):
        self.config = config
        self.models_dir = models_dir
        self.segmentation_model = (
            models_dir / "diarization" / "pyannote-segmentation-3.0" / "model.onnx"
        )
        self.embedding_model = models_dir / "diarization" / "3dspeaker-eres2net-base.onnx"
        self._config: Any = None
        self._diarizer: Any = None
        self._lock = threading.Lock()

    def warm_up(self) -> None:
        self._ensure_loaded()

    def _ensure_loaded(self) -> None:
        if self._diarizer is not None:
            return
        with self._lock:
            if self._diarizer is not None:
                return
            try:
                import sherpa_onnx
            except ImportError as exc:
                raise ModelUnavailableError(
                    "sherpa-onnx diarization is selected but unavailable. "
                    "Install the 'diarization' extra."
                ) from exc
            if not self.segmentation_model.is_file() or not self.embedding_model.is_file():
                raise ModelUnavailableError(
                    "Diarization models are missing. "
                    "Run: python scripts/download_models.py diarization"
                )
            verify_model_cache(self.models_dir, "diarization")
            config = sherpa_onnx.OfflineSpeakerDiarizationConfig(
                segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
                    pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(
                        model=str(self.segmentation_model)
                    )
                ),
                embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                    model=str(self.embedding_model)
                ),
                clustering=sherpa_onnx.FastClusteringConfig(
                    num_clusters=1, threshold=self.config.clustering_threshold
                ),
                min_duration_on=0.3,
                min_duration_off=0.5,
            )
            if not config.validate():
                raise ModelUnavailableError("Invalid sherpa-onnx diarization model configuration")
            self._config = config
            self._diarizer = sherpa_onnx.OfflineSpeakerDiarization(config)

    def _process(self, audio: AudioStream, num_clusters: int) -> list[DiarizedSegment]:
        self._ensure_loaded()
        with self._lock:
            self._config.clustering.num_clusters = num_clusters
            self._diarizer.set_config(self._config)
            try:
                result = self._diarizer.process(audio.samples)
            except Exception as exc:
                raise DiarizationError(f"sherpa-onnx diarization failed: {exc}") from exc
        return [
            DiarizedSegment(float(item.start), float(item.end), f"SPEAKER_{item.speaker:02d}")
            for item in result.sort_by_start_time()
        ]

    def diarize(self, audio: AudioStream) -> list[DiarizedSegment]:
        requested = self.config.expected_speakers or -1
        segments = self._process(audio, requested)
        count = len({item.speaker_label for item in segments})
        if self.config.expected_speakers is None and count:
            if count < self.config.min_speakers:
                segments = self._process(audio, self.config.min_speakers)
            elif count > self.config.max_speakers:
                segments = self._process(audio, self.config.max_speakers)
        if self.config.overlap_detection:
            return segments
        totals: dict[str, float] = {}
        for item in segments:
            totals[item.speaker_label] = totals.get(item.speaker_label, 0.0) + item.duration_seconds
        boundaries = sorted(
            {value for item in segments for value in (item.start_seconds, item.end_seconds)}
        )
        resolved: list[DiarizedSegment] = []
        for start, end in zip(boundaries, boundaries[1:], strict=False):
            active = {
                item.speaker_label
                for item in segments
                if item.start_seconds < end and item.end_seconds > start
            }
            if not active:
                continue
            label = sorted(active, key=lambda value: (-totals[value], value))[0]
            if resolved and resolved[-1].speaker_label == label:
                previous = resolved[-1]
                resolved[-1] = DiarizedSegment(previous.start_seconds, end, previous.speaker_label)
            else:
                resolved.append(DiarizedSegment(start, end, label))
        return resolved
