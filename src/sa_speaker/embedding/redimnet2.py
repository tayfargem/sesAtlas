import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from sa_core.exceptions import InvalidAudioError, ModelUnavailableError
from sa_core.utils.model_manifest import verify_model_cache
from sa_core.utils.normalization import normalize_l2

from .base import SpeakerEmbedder


class RedimNet2Embedder(SpeakerEmbedder):
    def __init__(
        self,
        models_dir: Path,
        model: str = "b2",
        device: str = "cpu",
        *,
        batch_size: int = 32,
    ):
        self.models_dir = models_dir
        self.model_name = model
        self.device = device
        self.batch_size = max(1, int(batch_size))
        self._model: Any = None
        self._dimension: int | None = None
        self._lock = threading.Lock()

    @property
    def model_key(self) -> str:
        return f"redimnet2_{self.model_name}"

    def _load(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                import torch
            except ImportError as exc:
                raise ModelUnavailableError(
                    "ReDimNet2 is selected but PyTorch is unavailable. "
                    "Install the 'redimnet2' extra."
                ) from exc
            torch.hub.set_dir(str(self.models_dir / "redimnet2" / "torchhub"))
            verify_model_cache(self.models_dir, "redimnet2")
            repository = self.models_dir / "redimnet2" / "repository"
            if not (repository / "hubconf.py").is_file():
                raise ModelUnavailableError(
                    f"ReDimNet2 repository is missing at {repository}. "
                    "Run: python scripts/download_models.py redimnet2"
                )
            try:
                self._model = (
                    torch.hub.load(
                        str(repository),
                        "redimnet2",
                        source="local",
                        model_name=self.model_name,
                        train_type="lm",
                        pretrained=True,
                    )
                    .to(self.device)
                    .eval()
                )
            except Exception as exc:
                raise ModelUnavailableError(f"Unable to load ReDimNet2: {exc}") from exc
            return self._model

    def embed(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        if sample_rate != 16000:
            raise ValueError("ReDimNet2 expects preprocessed 16 kHz audio")
        audio_array = np.asarray(audio, dtype=np.float32).reshape(-1)
        if audio_array.size < 400:
            raise InvalidAudioError(
                "Audio duration is too short for ReDimNet2 embedding extraction"
            )
        model = self._load()
        import torch

        waveform = torch.from_numpy(audio_array).unsqueeze(0).to(self.device)
        with torch.inference_mode():
            output = model(waveform)
        vector = normalize_l2(output.detach().cpu().numpy().reshape(-1))
        self._dimension = vector.size
        return vector

    def embed_batch(self, audio: Sequence[np.ndarray], sample_rate: int) -> np.ndarray:
        if not audio:
            return np.empty((0, self.dimension), dtype=np.float32)
        if sample_rate != 16000:
            raise ValueError("ReDimNet2 expects preprocessed 16 kHz audio")
        audio_arrays = [np.asarray(item, dtype=np.float32).reshape(-1) for item in audio]
        for arr in audio_arrays:
            if arr.size < 400:
                raise InvalidAudioError(
                    "Audio duration is too short for ReDimNet2 embedding extraction"
                )
        model = self._load()
        import torch

        from sa_core.utils.normalization import normalize_l2_batch

        order = sorted(range(len(audio_arrays)), key=lambda i: audio_arrays[i].size)
        restored: list[np.ndarray | None] = [None] * len(audio_arrays)
        with torch.inference_mode():
            for start in range(0, len(order), self.batch_size):
                chunk_indices = order[start : start + self.batch_size]
                chunk = [audio_arrays[i] for i in chunk_indices]
                max_len = max(arr.size for arr in chunk)
                min_len = min(arr.size for arr in chunk)
                if min_len == max_len:
                    stacked = np.stack(chunk)
                else:
                    stacked = np.zeros((len(chunk), max_len), dtype=np.float32)
                    for idx, arr in enumerate(chunk):
                        stacked[idx] = np.pad(arr, (0, max_len - arr.size), mode="wrap")
                waveform = torch.from_numpy(stacked).to(self.device)
                output = model(waveform)
                rows = output.detach().cpu().numpy().reshape(len(chunk), -1)
                for idx, orig_idx in enumerate(chunk_indices):
                    restored[orig_idx] = rows[idx]
        embeddings = normalize_l2_batch(
            np.stack([row for row in restored if row is not None], axis=0)
        )
        self._dimension = embeddings.shape[1]
        return embeddings

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            self.embed(np.zeros(16000, dtype=np.float32) + 1e-4, 16000)
        assert self._dimension is not None
        return self._dimension
