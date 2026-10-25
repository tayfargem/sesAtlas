"""Native pyannote.audio speaker diarization backend."""

from __future__ import annotations

import contextlib
import os
import threading
from pathlib import Path
from typing import Any

from sa_core.config.models import DiarizationConfig
from sa_core.exceptions import DiarizationError, ModelUnavailableError
from sa_core.types import AudioStream, DiarizedSegment
from sa_core.utils.device import resolve_device

from .base import SpeakerDiarizer
from .postprocess import resolve_overlaps
from .refine import prune_spurious_clusters

DEFAULT_PYANNOTE_MODEL = "pyannote/speaker-diarization-3.1"


class PyAnnoteDiarizer(SpeakerDiarizer):
    """pyannote.audio pipeline adapter with lazy loading and thread safety."""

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
        self.model_id = config.model or DEFAULT_PYANNOTE_MODEL
        self.hf_token = config.hf_token
        self._pipeline: Any = None
        self._lock = threading.Lock()

    def warm_up(self) -> None:
        self._ensure_loaded()

    def _build_pipeline(self) -> Any:
        try:
            from pyannote.audio import Pipeline
        except ImportError as exc:
            raise ModelUnavailableError(
                "pyannote.audio diarization is selected but unavailable. "
                "Install the 'diarization-pyannote' extra: pip install '.[diarization-pyannote]'"
            ) from exc

        try:
            import torch
        except ImportError as exc:
            raise ModelUnavailableError("PyTorch runtime is not available") from exc

        token = self.hf_token or os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN")

        try:
            # Hugging Face token parameter name compatibility (token or use_auth_token)
            try:
                pipeline = Pipeline.from_pretrained(self.model_id, token=token)
            except TypeError:
                pipeline = Pipeline.from_pretrained(self.model_id, use_auth_token=token)
        except Exception as exc:
            raise ModelUnavailableError(
                f"Could not load pyannote diarization pipeline '{self.model_id}': {exc}"
            ) from exc

        if pipeline is None:
            raise ModelUnavailableError(
                f"pyannote diarization pipeline '{self.model_id}' could not be loaded. "
                "Ensure valid Hugging Face access token and model acceptance terms."
            )

        resolved_device = resolve_device(self.device)  # type: ignore[arg-type]
        target_device = torch.device(resolved_device)
        with contextlib.suppress(Exception):
            pipeline.to(target_device)

        return pipeline

    def _ensure_loaded(self) -> Any:
        if self._pipeline is not None:
            return self._pipeline
        with self._lock:
            if self._pipeline is not None:
                return self._pipeline
            self._pipeline = self._build_pipeline()
            return self._pipeline

    def _process(self, audio: AudioStream) -> list[DiarizedSegment]:
        pipeline = self._ensure_loaded()
        try:
            import torch
        except ImportError as exc:
            raise ModelUnavailableError("PyTorch runtime is not available") from exc

        samples = audio.samples
        if samples.ndim == 1:
            waveform = torch.from_numpy(samples).unsqueeze(0).float()
        else:
            waveform = torch.from_numpy(samples).float()

        params: dict[str, Any] = {}
        if self.config.expected_speakers is not None:
            params["num_speakers"] = int(self.config.expected_speakers)
        else:
            if self.config.min_speakers:
                params["min_speakers"] = int(self.config.min_speakers)
            if self.config.max_speakers:
                params["max_speakers"] = int(self.config.max_speakers)

        try:
            diarization_output = pipeline(
                {"waveform": waveform, "sample_rate": int(audio.sample_rate)},
                **params,
            )
        except Exception as exc:
            raise DiarizationError(f"pyannote diarization failed: {exc}") from exc

        speaker_map: dict[str, str] = {}
        segments: list[DiarizedSegment] = []
        for turn, _, speaker in diarization_output.itertracks(yield_label=True):
            raw_speaker = str(speaker)
            if raw_speaker not in speaker_map:
                speaker_map[raw_speaker] = f"SPEAKER_{len(speaker_map):02d}"
            canonical_speaker = speaker_map[raw_speaker]
            segments.append(DiarizedSegment(float(turn.start), float(turn.end), canonical_speaker))

        segments.sort(key=lambda item: item.start_seconds)
        return segments

    def diarize(self, audio: AudioStream) -> list[DiarizedSegment]:
        segments = self._process(audio)
        min_cluster = float(getattr(self.config, "min_cluster_duration", 0.5))
        if self.config.overlap_detection:
            return prune_spurious_clusters(segments, min_cluster_duration_seconds=min_cluster)
        resolved = resolve_overlaps(segments)
        return prune_spurious_clusters(resolved, min_cluster_duration_seconds=min_cluster)
