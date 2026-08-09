import json
import os
from collections.abc import Sequence
from pathlib import Path
from threading import RLock

import numpy as np

from speaker_recognition.domain.models import SpeakerCandidate, SpeakerProfile
from speaker_recognition.exceptions import (
    EmbeddingDimensionMismatchError,
    ModelUnavailableError,
    SearchIndexMismatchError,
)
from speaker_recognition.utils.normalization import normalize_l2

from .base import SpeakerSearchBackend


class FaissSearchBackend(SpeakerSearchBackend):
    def __init__(self, path: Path, model_key: str, dimension: int):
        try:
            import faiss
        except ImportError as exc:
            raise ModelUnavailableError("FAISS is selected but faiss-cpu is not installed") from exc
        self.faiss = faiss
        self.path = path
        self.metadata_path = path.with_suffix(path.suffix + ".json")
        self.model_key = model_key
        self.dimension = dimension
        self._index = faiss.IndexIDMap2(faiss.IndexFlatIP(dimension))
        self._speaker_ids: dict[int, str] = {}
        self.revision = 0
        self._lock = RLock()

    def search(self, query: np.ndarray, top_k: int) -> list[SpeakerCandidate]:
        value = normalize_l2(query)
        if value.size != self.dimension:
            raise EmbeddingDimensionMismatchError("Query dimension does not match FAISS index")
        with self._lock:
            if self._index.ntotal == 0:
                return []
            scores, ids = self._index.search(value.reshape(1, -1), min(top_k, self._index.ntotal))
            return [
                SpeakerCandidate(self._speaker_ids[int(identifier)], float(score), int(identifier))
                for score, identifier in zip(scores[0], ids[0], strict=True)
                if int(identifier) >= 0 and int(identifier) in self._speaker_ids
            ]

    def rebuild(self, profiles: Sequence[SpeakerProfile], revision: int = 0) -> None:
        selected = list(profiles)
        for profile in selected:
            if profile.model_key != self.model_key or profile.dimension != self.dimension:
                raise EmbeddingDimensionMismatchError(
                    "Profile is incompatible with the FAISS index"
                )
        with self._lock:
            self._index = self.faiss.IndexIDMap2(self.faiss.IndexFlatIP(self.dimension))
            self._speaker_ids = {}
            if selected:
                vectors = np.ascontiguousarray(
                    np.stack([normalize_l2(item.embedding) for item in selected]), dtype=np.float32
                )
                ids = np.asarray([item.internal_id for item in selected], dtype=np.int64)
                self._index.add_with_ids(vectors, ids)
                self._speaker_ids = {item.internal_id: item.speaker_id for item in selected}
            self.revision = revision
            self.save()

    def add_or_update(self, profile: SpeakerProfile) -> None:
        if profile.dimension != self.dimension or profile.model_key != self.model_key:
            raise EmbeddingDimensionMismatchError("Profile is incompatible with the FAISS index")
        with self._lock:
            ids = np.asarray([profile.internal_id], dtype=np.int64)
            self._index.remove_ids(ids)
            self._index.add_with_ids(normalize_l2(profile.embedding).reshape(1, -1), ids)
            self._speaker_ids[profile.internal_id] = profile.speaker_id

    def remove(self, internal_id: int) -> None:
        with self._lock:
            self._index.remove_ids(np.asarray([internal_id], dtype=np.int64))
            self._speaker_ids.pop(internal_id, None)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_index = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp_meta = self.metadata_path.with_suffix(self.metadata_path.suffix + ".tmp")
        self.faiss.write_index(self._index, str(tmp_index))
        metadata = {
            "model_key": self.model_key,
            "dimension": self.dimension,
            "metric": "cosine",
            "normalization": "l2",
            "index_type": "flat_ip",
            "vector_count": int(self._index.ntotal),
            "catalog_revision": self.revision,
            "speaker_ids": {str(key): value for key, value in self._speaker_ids.items()},
        }
        tmp_meta.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        os.replace(tmp_index, self.path)
        os.replace(tmp_meta, self.metadata_path)

    def load(self) -> None:
        if not self.path.is_file() or not self.metadata_path.is_file():
            raise SearchIndexMismatchError("FAISS index or metadata file is missing")
        metadata = json.loads(self.metadata_path.read_text(encoding="utf-8"))
        expected = {
            "model_key": self.model_key,
            "dimension": self.dimension,
            "metric": "cosine",
            "normalization": "l2",
            "index_type": "flat_ip",
        }
        for key, value in expected.items():
            if metadata.get(key) != value:
                raise SearchIndexMismatchError(
                    f"FAISS metadata mismatch for {key}: {metadata.get(key)!r} != {value!r}"
                )
        index = self.faiss.read_index(str(self.path))
        if index.d != self.dimension or index.ntotal != metadata.get("vector_count"):
            raise SearchIndexMismatchError("FAISS index content does not match metadata")
        self._index = index
        self._speaker_ids = {int(key): value for key, value in metadata["speaker_ids"].items()}
        self.revision = int(metadata.get("catalog_revision", 0))
