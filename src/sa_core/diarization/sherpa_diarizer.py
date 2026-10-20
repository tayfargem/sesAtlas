import queue
import threading
from pathlib import Path
from typing import Any

from sa_core.config.models import DiarizationConfig
from sa_core.exceptions import DiarizationError, ModelUnavailableError
from sa_core.types import AudioStream, DiarizedSegment
from sa_core.utils.device import cuda_is_available
from sa_core.utils.model_manifest import verify_model_cache

from .base import SpeakerDiarizer
from .postprocess import resolve_overlaps
from .refine import prune_spurious_clusters


def _resolve_onnx_provider(device: str) -> str:
    want_cuda = device == "cuda" or (device == "auto" and cuda_is_available())
    if not want_cuda:
        return "cpu"
    try:
        import onnxruntime as ort
    except ImportError:
        return "cpu"
    providers: list[str] = list(getattr(ort, "get_available_providers", lambda: [])())
    return "cuda" if "CUDAExecutionProvider" in providers else "cpu"


class SherpaOnnxDiarizer(SpeakerDiarizer):
    def __init__(
        self,
        config: DiarizationConfig,
        models_dir: Path,
        *,
        device: str = "auto",
        num_threads: int = 4,
    ):
        self.config = config
        self.models_dir = models_dir
        self.device = device
        self.num_threads = max(1, int(num_threads))
        self.segmentation_model = (
            models_dir / "diarization" / "pyannote-segmentation-3.0" / "model.onnx"
        )
        self.embedding_model = models_dir / "diarization" / "3dspeaker-eres2net-base.onnx"
        self._config: Any = None
        self._diarizer: Any = None
        self._lock = threading.Lock()
        self._pool: queue.LifoQueue[tuple[Any, Any]] = queue.LifoQueue()

    def warm_up(self) -> None:
        self._ensure_loaded()

    def _build_pipeline(self) -> tuple[Any, Any]:
        try:
            import sherpa_onnx
        except ImportError as exc:
            raise ModelUnavailableError(
                "sherpa-onnx diarization is selected but unavailable. "
                "Install the 'diarization' extra."
            ) from exc
        if not self.segmentation_model.is_file() or not self.embedding_model.is_file():
            raise ModelUnavailableError(
                "Diarization models are missing. Run: python scripts/download_models.py diarization"
            )
        verify_model_cache(self.models_dir, "diarization")
        provider = _resolve_onnx_provider(self.device)
        config = sherpa_onnx.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
                pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(
                    model=str(self.segmentation_model)
                ),
                num_threads=self.num_threads,
                provider=provider,
            ),
            embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                model=str(self.embedding_model),
                num_threads=self.num_threads,
                provider=provider,
            ),
            clustering=sherpa_onnx.FastClusteringConfig(
                num_clusters=1, threshold=self.config.clustering_threshold
            ),
            min_duration_on=float(getattr(self.config, "min_duration_on", 0.3)),
            min_duration_off=float(getattr(self.config, "min_duration_off", 0.5)),
        )
        if not config.validate():
            raise ModelUnavailableError("Invalid sherpa-onnx diarization model configuration")
        diarizer = sherpa_onnx.OfflineSpeakerDiarization(config)
        return config, diarizer

    def _ensure_loaded(self) -> None:
        if self._diarizer is not None:
            return
        with self._lock:
            if self._diarizer is not None:
                return
            self._config, self._diarizer = self._build_pipeline()
            self._pool.put((self._config, self._diarizer))

    def _acquire_pipeline(self) -> tuple[Any, Any]:
        self._ensure_loaded()
        try:
            return self._pool.get_nowait()
        except queue.Empty:
            return self._build_pipeline()

    def _release_pipeline(self, item: tuple[Any, Any]) -> None:
        self._pool.put(item)

    def _process(self, audio: AudioStream, num_clusters: int) -> list[DiarizedSegment]:
        config, diarizer = self._acquire_pipeline()
        try:
            config.clustering.num_clusters = num_clusters
            diarizer.set_config(config)
            try:
                result = diarizer.process(audio.samples)
            except Exception as exc:
                raise DiarizationError(f"sherpa-onnx diarization failed: {exc}") from exc
        finally:
            self._release_pipeline((config, diarizer))
        return [
            DiarizedSegment(float(item.start), float(item.end), f"SPEAKER_{item.speaker:02d}")
            for item in result.sort_by_start_time()
        ]

    def diarize(self, audio: AudioStream) -> list[DiarizedSegment]:
        requested = self.config.expected_speakers or -1
        segments = self._process(audio, requested)
        count = len({item.speaker_label for item in segments})
        if self.config.expected_speakers is None and count and count > self.config.max_speakers:
            segments = self._process(audio, self.config.max_speakers)
        min_cluster = float(getattr(self.config, "min_cluster_duration", 0.5))
        if self.config.overlap_detection:
            return prune_spurious_clusters(segments, min_cluster_duration_seconds=min_cluster)
        # The shared resolver, not a private copy: it merges same-speaker
        # neighbours only when they are contiguous, so a silent gap between two
        # segments of the same speaker stays two segments instead of being
        # bridged into one that claims speech through the silence.
        resolved = resolve_overlaps(segments)
        return prune_spurious_clusters(resolved, min_cluster_duration_seconds=min_cluster)
