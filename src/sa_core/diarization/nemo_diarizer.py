"""NVIDIA NeMo speaker diarization backend."""

from __future__ import annotations

import contextlib
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

import soundfile as sf

from sa_core.config.models import DiarizationConfig
from sa_core.exceptions import DiarizationError, ModelUnavailableError
from sa_core.types import AudioStream, DiarizedSegment
from sa_core.utils.device import resolve_device

from .base import SpeakerDiarizer
from .postprocess import resolve_overlaps
from .refine import prune_spurious_clusters

DEFAULT_NEMO_MODEL = "diar_msdd_telephonic"


class NemoDiarizer(SpeakerDiarizer):
    """NVIDIA NeMo diarization adapter with lazy loading and thread safety."""

    def __init__(
        self,
        config: DiarizationConfig,
        models_dir: Path,
        *,
        device: str = "auto",
        num_threads: int = 4,
    ) -> None:
        self.config = config
        self.models_dir = models_dir
        self.device = device
        self.num_threads = max(1, int(num_threads))
        self.model_id = config.model or DEFAULT_NEMO_MODEL
        self._model: Any = None
        self._lock = threading.Lock()

    def warm_up(self) -> None:
        self._ensure_loaded()

    def _build_model(self) -> Any:
        try:
            import nemo.collections.asr as nemo_asr  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ModelUnavailableError(
                "NVIDIA NeMo diarization is selected but unavailable. "
                "Install the 'diarization-nemo' extra or pip install 'nemo_toolkit[asr]'"
            ) from exc

        try:
            import torch
        except ImportError as exc:
            raise ModelUnavailableError("PyTorch runtime is not available") from exc

        model_path = Path(self.model_id)
        try:
            if model_path.is_file():
                model = nemo_asr.models.EncDecDiarLabelModel.restore_from(str(model_path))
            else:
                model = nemo_asr.models.EncDecDiarLabelModel.from_pretrained(
                    model_name=self.model_id
                )
        except Exception as exc:
            raise ModelUnavailableError(
                f"Could not load NVIDIA NeMo diarization model '{self.model_id}': {exc}"
            ) from exc

        resolved_device = resolve_device(self.device)  # type: ignore[arg-type]
        target_device = torch.device(resolved_device)
        with contextlib.suppress(Exception):
            model.to(target_device)
            model.eval()

        return model

    def _ensure_loaded(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            self._model = self._build_model()
            return self._model

    def _process(self, audio: AudioStream) -> list[DiarizedSegment]:
        model = self._ensure_loaded()

        # NeMo diarization models natively expect file paths or temporary WAV buffers
        temp_wav: str | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as fp:
                temp_wav = fp.name
                sf.write(temp_wav, audio.samples, int(audio.sample_rate), format="WAV")

            max_spk = self.config.expected_speakers or self.config.max_speakers
            min_spk = self.config.expected_speakers or self.config.min_speakers

            try:
                if hasattr(model, "diarize"):
                    raw_results = model.diarize(
                        audio_file=temp_wav,
                        max_speakers=max_spk,
                        min_speakers=min_spk,
                    )
                else:
                    # Generic inference fallback on the loaded NeMo model
                    raw_results = (
                        model.forward_file(temp_wav) if hasattr(model, "forward_file") else []
                    )
            except Exception as exc:
                raise DiarizationError(f"NVIDIA NeMo diarization failed: {exc}") from exc

            segments: list[DiarizedSegment] = []
            speaker_map: dict[str, str] = {}

            if isinstance(raw_results, list):
                for item in raw_results:
                    if isinstance(item, DiarizedSegment):
                        segments.append(item)
                    elif isinstance(item, (tuple, list)) and len(item) >= 3:
                        start, end, spk = item[0], item[1], item[2]
                        raw_spk = str(spk)
                        if raw_spk not in speaker_map:
                            speaker_map[raw_spk] = f"SPEAKER_{len(speaker_map):02d}"
                        segments.append(
                            DiarizedSegment(float(start), float(end), speaker_map[raw_spk])
                        )
                    elif isinstance(item, dict) and "start" in item and "end" in item:
                        start, end = float(item["start"]), float(item["end"])
                        raw_spk = str(item.get("speaker", "0"))
                        if raw_spk not in speaker_map:
                            speaker_map[raw_spk] = f"SPEAKER_{len(speaker_map):02d}"
                        segments.append(DiarizedSegment(start, end, speaker_map[raw_spk]))
            segments.sort(key=lambda s: s.start_seconds)
            return segments

        finally:
            if temp_wav and os.path.exists(temp_wav):
                with contextlib.suppress(OSError):
                    os.remove(temp_wav)

    def diarize(self, audio: AudioStream) -> list[DiarizedSegment]:
        segments = self._process(audio)
        min_cluster = float(getattr(self.config, "min_cluster_duration", 0.5))
        if self.config.overlap_detection:
            return prune_spurious_clusters(segments, min_cluster_duration_seconds=min_cluster)
        resolved = resolve_overlaps(segments)
        return prune_spurious_clusters(resolved, min_cluster_duration_seconds=min_cluster)
