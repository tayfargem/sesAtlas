import json
import os
from collections.abc import Sequence
from pathlib import Path
from threading import RLock
from typing import Any

import numpy as np

from sa_core.exceptions import (
    EmbeddingDimensionMismatchError,
    ModelUnavailableError,
    SearchIndexMismatchError,
)
from sa_core.utils.normalization import normalize_l2_batch
from sa_speaker.config import SearchConfig
from sa_speaker.matching import (
    hybrid_retrieval_score,
    merge_candidate_terms,
    simhash_codes,
)
from sa_speaker.types import (
    QueryEmbeddingSet,
    SpeakerProfile,
    SpeakerReference,
)

from .base import CandidateSearchBackend


class FaissSearchBackend(CandidateSearchBackend):
    scoring_version = 3

    def __init__(
        self,
        path: Path,
        model_key: str,
        dimension: int,
        config: SearchConfig | None = None,
        profile_mode: str = "multi_reference",
    ):
        try:
            import faiss
        except ImportError as exc:
            raise ModelUnavailableError("FAISS is selected but faiss-cpu is not installed") from exc
        super().__init__(model_key, dimension, config)
        self.faiss = faiss
        self.path = path
        self.metadata_path = path.with_suffix(path.suffix + ".json")
        self.centroid_path = path.with_suffix(path.suffix + ".centroids")
        self.binary_path = path.with_suffix(path.suffix + ".binary")
        self.centroid_binary_path = path.with_suffix(path.suffix + ".centroids.binary")
        self._index = self._new_float_index()
        self._centroid_index = self._new_float_index()
        self._binary_index = self._new_binary_index()
        self._centroid_binary_index = self._new_binary_index()
        self.profile_mode = profile_mode
        self._sub_center_by_id: dict[int, str] = {}
        self.revision = 0
        self._lock = RLock()

    def _new_float_index(self, training: np.ndarray | None = None):
        index_type = self.config.faiss.index_type
        if index_type == "ivf_flat" and training is not None and training.shape[0] > 0:
            nlist = min(self.config.faiss.nlist, training.shape[0])
            index = self.faiss.IndexIVFFlat(
                self.faiss.IndexFlatIP(self.dimension),
                self.dimension,
                nlist,
                self.faiss.METRIC_INNER_PRODUCT,
            )
            index.nprobe = min(self.config.faiss.nprobe, nlist)
            index.train(training)
            return self.faiss.IndexIDMap2(index)
        if index_type == "hnsw":
            return self.faiss.IndexIDMap2(
                self.faiss.IndexHNSWFlat(self.dimension, 32, self.faiss.METRIC_INNER_PRODUCT)
            )
        return self.faiss.IndexIDMap2(self.faiss.IndexFlatIP(self.dimension))

    def _new_binary_index(self, codes: np.ndarray | None = None):
        index_type = self.config.faiss.index_type
        if index_type == "ivf_flat" and codes is not None and codes.shape[0] > 0:
            nlist = min(self.config.faiss.nlist, codes.shape[0])
            index = self.faiss.IndexBinaryIVF(
                self.faiss.IndexBinaryFlat(self.config.simhash_bits),
                self.config.simhash_bits,
                nlist,
            )
            index.nprobe = min(self.config.faiss.nprobe, nlist)
            index.train(codes)
            return self.faiss.IndexBinaryIDMap2(index)
        return self.faiss.IndexBinaryIDMap2(self.faiss.IndexBinaryFlat(self.config.simhash_bits))

    def _index_descriptor(self) -> str:
        float_kind = self.config.faiss.index_type
        binary_kind = "binary_ivf" if self.config.faiss.index_type == "ivf_flat" else "binary_flat"
        return f"{float_kind}+{binary_kind}"

    def _enable_direct_map(self, index) -> None:
        if self.config.faiss.index_type == "ivf_flat":
            inner: Any = self.faiss.downcast_index(index.index)
            direct_map: Any = getattr(self.faiss, "DirectMap", None)
            inner.set_direct_map_type(direct_map.Hashtable)

    @staticmethod
    def _float_similarity(score: float, metric: str, l2_transform: str = "linear") -> float:
        if metric == "l2":
            d = float(np.sqrt(max(0.0, 2.0 - 2.0 * score)))
            if l2_transform == "exponential":
                return np.exp(-d)
            if l2_transform == "squared":
                return 1.0 - (d / 2.0) ** 2
            return 1.0 - d / 2.0
        if metric == "hybrid":
            return (score + 1.0) / 2.0
        return score

    def _collect_float_hits(
        self,
        index,
        queries: np.ndarray,
        count: int,
        metric: str,
        sums: dict[int, float],
        weight_sums: dict[int, float],
        query_weights: np.ndarray,
    ) -> None:
        if index.ntotal == 0:
            return
        values = normalize_l2_batch(queries)
        scores, identifiers = index.search(values, min(count, index.ntotal))
        for row_idx, (row_scores, row_ids) in enumerate(zip(scores, identifiers, strict=True)):
            w = float(query_weights[row_idx])
            for score, identifier in zip(row_scores, row_ids, strict=True):
                if int(identifier) < 0:
                    continue
                key = int(identifier)
                value = self._float_similarity(float(score), metric, self.config.l2_transform)
                sums[key] = sums.get(key, 0.0) + value * w
                weight_sums[key] = weight_sums.get(key, 0.0) + w

    def _collect_binary_hits(
        self,
        index,
        queries: np.ndarray,
        count: int,
        sums: dict[int, float],
        weight_sums: dict[int, float],
        query_weights: np.ndarray,
    ) -> None:
        if index.ntotal == 0:
            return
        codes = simhash_codes(queries, self.config.simhash_bits, self.config.simhash_seed)
        distances, identifiers = index.search(codes, min(count, index.ntotal))
        for row_idx, (row_distances, row_ids) in enumerate(
            zip(distances, identifiers, strict=True)
        ):
            w = float(query_weights[row_idx])
            for distance, identifier in zip(row_distances, row_ids, strict=True):
                if int(identifier) < 0:
                    continue
                key = int(identifier)
                value = 1.0 - float(distance) / self.config.simhash_bits
                sums[key] = sums.get(key, 0.0) + value * w
                weight_sums[key] = weight_sums.get(key, 0.0) + w

    def _collect_centroid_float_hits(
        self,
        index,
        query: np.ndarray,
        metric: str,
        sums: dict[str, float],
        weight_sums: dict[str, float],
    ) -> None:
        if index.ntotal == 0:
            return
        values = normalize_l2_batch(query.reshape(1, -1))
        scores, identifiers = index.search(values, min(index.ntotal, self.config.centroid_top_k))
        for score, identifier in zip(scores[0], identifiers[0], strict=True):
            speaker_id = self._speaker_id_for(int(identifier))
            if speaker_id is None:
                continue
            value = self._float_similarity(float(score), metric, self.config.l2_transform)
            if speaker_id not in sums or value > sums[speaker_id]:
                sums[speaker_id] = value
                weight_sums[speaker_id] = 1.0

    def _collect_centroid_binary_hits(
        self,
        index,
        query: np.ndarray,
        sums: dict[str, float],
        weight_sums: dict[str, float],
    ) -> None:
        if index.ntotal == 0:
            return
        codes = simhash_codes(
            query.reshape(1, -1), self.config.simhash_bits, self.config.simhash_seed
        )
        distances, identifiers = index.search(codes, min(index.ntotal, self.config.centroid_top_k))
        for distance, identifier in zip(distances[0], identifiers[0], strict=True):
            speaker_id = self._speaker_id_for(int(identifier))
            if speaker_id is None:
                continue
            value = 1.0 - float(distance) / self.config.simhash_bits
            if speaker_id not in sums or value > sums[speaker_id]:
                sums[speaker_id] = value
                weight_sums[speaker_id] = 1.0

    def _speaker_id_for(self, identifier: int) -> str | None:
        """Resolve a centroid-index id (speaker or sub-center vector) to a speaker."""
        if identifier >= 0:
            speaker_id = self._profiles_by_internal.get(identifier)
            return speaker_id if speaker_id is not None else self._sub_center_by_id.get(identifier)
        return self._sub_center_by_id.get(identifier)

    def _candidate_speakers(self, query: QueryEmbeddingSet, metric: str) -> list[str]:
        with self._lock:
            metrics = ("cosine", "hamming") if metric == "hybrid" else (metric,)
            reference_sums: dict[str, dict[int, float]] = {m: {} for m in metrics}
            reference_weight_sums: dict[str, dict[int, float]] = {m: {} for m in metrics}
            profile_sums: dict[str, dict[str, float]] = {m: {} for m in metrics}
            profile_weight_sums: dict[str, dict[str, float]] = {m: {} for m in metrics}

            for retrieval_metric in metrics:
                if retrieval_metric in {"cosine", "l2"} or (
                    metric == "hybrid" and retrieval_metric == "cosine"
                ):
                    mapped = "cosine" if metric == "hybrid" else retrieval_metric
                    self._collect_float_hits(
                        self._index,
                        query.windows,
                        self.config.reference_top_k,
                        mapped,
                        reference_sums[retrieval_metric],
                        reference_weight_sums[retrieval_metric],
                        query.weights,
                    )
                    self._collect_centroid_float_hits(
                        self._centroid_index,
                        query.centroid,
                        mapped,
                        profile_sums[retrieval_metric],
                        profile_weight_sums[retrieval_metric],
                    )
                else:
                    self._collect_binary_hits(
                        self._binary_index,
                        query.windows,
                        self.config.reference_top_k,
                        reference_sums[retrieval_metric],
                        reference_weight_sums[retrieval_metric],
                        query.weights,
                    )
                    self._collect_centroid_binary_hits(
                        self._centroid_binary_index,
                        query.centroid,
                        profile_sums[retrieval_metric],
                        profile_weight_sums[retrieval_metric],
                    )

            def reference_term(speaker_id: str) -> float | None:
                values: list[float] = []
                for reference in self._references_by_speaker.get(speaker_id, []):
                    means: dict[str, float | None] = {}
                    for name, table, weight_table in zip(
                        metrics,
                        [reference_sums[m] for m in metrics],
                        [reference_weight_sums[m] for m in metrics],
                        strict=True,
                    ):
                        total = table.get(reference.internal_id)
                        means[name] = (
                            total / max(weight_table.get(reference.internal_id, 1.0), 1e-10)
                            if total is not None
                            else None
                        )
                    if metric == "hybrid":
                        value: float | None = hybrid_retrieval_score(
                            means.get("cosine"),
                            means.get("hamming"),
                            self.config.hybrid.cosine_weight,
                            self.config.hybrid.hamming_weight,
                        )
                    else:
                        value = means.get(metric)
                    if value is not None:
                        values.append(value)
                return max(values) if values else None

            def centroid_term(speaker_id: str) -> float | None:
                means: dict[str, float | None] = {}
                for name in metrics:
                    total = profile_sums[name].get(speaker_id)
                    weight = profile_weight_sums[name].get(speaker_id, 0.0)
                    means[name] = total / max(weight, 1e-10) if total is not None else None
                if metric == "hybrid":
                    return hybrid_retrieval_score(
                        means.get("cosine"),
                        means.get("hamming"),
                        self.config.hybrid.cosine_weight,
                        self.config.hybrid.hamming_weight,
                    )
                return means.get(metric)

            speakers = set(self._profiles_by_speaker) | set(self._references_by_speaker)
            scored: dict[str, float] = {}
            for speaker_id in speakers:
                merged = merge_candidate_terms(
                    reference_term(speaker_id),
                    centroid_term(speaker_id),
                    self.config.reference_evidence_weight,
                    self.config.centroid_evidence_weight,
                )
                if merged is not None:
                    scored[speaker_id] = merged
            return [
                speaker_id
                for speaker_id, _ in sorted(scored.items(), key=lambda item: (-item[1], item[0]))[
                    : self.config.max_candidate_speakers
                ]
            ]

    def rebuild(
        self,
        profiles: Sequence[SpeakerProfile],
        revision: int = 0,
        references: Sequence[SpeakerReference] | None = None,
    ) -> None:
        selected_profiles = list(profiles)
        selected_references = (
            list(references)
            if references is not None
            else self._synthetic_references(selected_profiles)
        )
        for profile in selected_profiles:
            if profile.model_key != self.model_key or profile.dimension != self.dimension:
                raise EmbeddingDimensionMismatchError(
                    "Profile or reference is incompatible with the FAISS index"
                )
            for vector in profile.sub_centers:
                if np.asarray(vector, dtype=np.float32).size != self.dimension:
                    raise EmbeddingDimensionMismatchError(
                        "Sub-center is incompatible with the FAISS index"
                    )
        for reference in selected_references:
            if reference.model_key != self.model_key or reference.dimension != self.dimension:
                raise EmbeddingDimensionMismatchError(
                    "Profile or reference is incompatible with the FAISS index"
                )
        with self._lock:
            selected_references = self.set_catalog(selected_profiles, selected_references)
            self._sub_center_by_id = {}
            if selected_references:
                vectors = normalize_l2_batch(
                    np.stack([item.embedding for item in selected_references])
                )
                ids = np.asarray([item.internal_id for item in selected_references], dtype=np.int64)
                codes = simhash_codes(vectors, self.config.simhash_bits, self.config.simhash_seed)
                self._index = self._new_float_index(vectors)
                self._binary_index = self._new_binary_index(codes)
                self._index.add_with_ids(vectors, ids)
                self._binary_index.add_with_ids(codes, ids)
                self._enable_direct_map(self._index)
            else:
                self._index = self._new_float_index()
                self._binary_index = self._new_binary_index()
            if selected_profiles:
                centroids = normalize_l2_batch(
                    np.stack([item.embedding for item in selected_profiles])
                )
                profile_ids = np.asarray(
                    [item.internal_id for item in selected_profiles], dtype=np.int64
                )
                sub_vectors: list[np.ndarray] = []
                sub_ids: list[int] = []
                for profile in selected_profiles:
                    for index, vector in enumerate(profile.sub_centers):
                        identifier = -(int(profile.internal_id) * 16 + index + 1)
                        self._sub_center_by_id[identifier] = profile.speaker_id
                        sub_vectors.append(
                            np.asarray(vector, dtype=np.float32).reshape(self.dimension)
                        )
                        sub_ids.append(identifier)
                profile_vectors = (
                    centroids
                    if not sub_vectors
                    else np.concatenate([centroids, np.stack(sub_vectors)])
                )
                centroid_ids = (
                    profile_ids
                    if not sub_ids
                    else np.concatenate([profile_ids, np.asarray(sub_ids, dtype=np.int64)])
                )
                codes = simhash_codes(
                    profile_vectors, self.config.simhash_bits, self.config.simhash_seed
                )
                self._centroid_index = self._new_float_index(profile_vectors)
                self._centroid_binary_index = self._new_binary_index(codes)
                self._centroid_index.add_with_ids(profile_vectors, centroid_ids)
                self._centroid_binary_index.add_with_ids(codes, centroid_ids)
                self._enable_direct_map(self._centroid_index)
            else:
                self._centroid_index = self._new_float_index()
                self._centroid_binary_index = self._new_binary_index()
            self.revision = revision
            self.save()

    def add_or_update(self, profile: SpeakerProfile) -> None:
        profiles = [
            item
            for item in self._profiles_by_speaker.values()
            if item.internal_id != profile.internal_id
        ]
        profiles.append(profile)
        profiles.sort(key=lambda item: item.internal_id)
        references = [
            item
            for item in self._references_by_id.values()
            if item.speaker_internal_id != profile.internal_id
        ]
        references.extend(self._synthetic_references([profile]))
        self.rebuild(profiles, self.revision, references)

    def remove(self, internal_id: int) -> None:
        profiles = [
            item for item in self._profiles_by_speaker.values() if item.internal_id != internal_id
        ]
        references = [
            item
            for item in self._references_by_id.values()
            if item.speaker_internal_id != internal_id
        ]
        self.rebuild(profiles, self.revision, references)

    def index_counts(self) -> dict[str, int]:
        """Return the currently loaded index counts for consistency checks.

        Exposes the state needed by ``search/factory.py`` without reaching into
        private index attributes.
        """
        with self._lock:
            return {
                "revision": self.revision,
                "reference_count": int(self._index.ntotal),
                "centroid_count": int(self._centroid_index.ntotal),
                "sub_center_count": len(self._sub_center_by_id),
            }

    def _metadata(self) -> dict:
        return {
            "scoring_version": self.scoring_version,
            "model_key": self.model_key,
            "dimension": self.dimension,
            "normalization": "l2",
            "index_type": self._index_descriptor(),
            "simhash_bits": self.config.simhash_bits,
            "simhash_seed": self.config.simhash_seed,
            "reference_count": int(self._index.ntotal),
            "vector_count": int(self._index.ntotal),
            "profile_count": len(self._profiles_by_speaker),
            "sub_center_count": len(self._sub_center_by_id),
            "profile_mode": self.profile_mode,
            "catalog_revision": self.revision,
            "sub_centers": {
                str(identifier): {"speaker_id": speaker_id}
                for identifier, speaker_id in self._sub_center_by_id.items()
            },
            "profiles": {
                str(item.internal_id): {
                    "speaker_id": item.speaker_id,
                    "display_name": item.display_name,
                    "reference_count": item.reference_count,
                }
                for item in self._profiles_by_speaker.values()
            },
            "references": {
                str(item.internal_id): {
                    "speaker_internal_id": item.speaker_internal_id,
                    "speaker_id": item.speaker_id,
                    "display_name": item.display_name,
                    "audio_sha256": item.audio_sha256,
                    "source_name": item.source_name,
                    "recording_id": item.recording_id,
                    "channel_index": item.channel_index,
                    "speech_duration_seconds": item.speech_duration_seconds,
                    "vad_activity_ratio": item.vad_activity_ratio,
                    "clipping_ratio": item.clipping_ratio,
                    "quality_score": item.quality_score,
                }
                for item in self._references_by_id.values()
            },
        }

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        targets = [self.path, self.centroid_path, self.binary_path, self.centroid_binary_path]
        temporaries = [path.with_suffix(path.suffix + ".tmp") for path in targets]
        metadata_tmp = self.metadata_path.with_suffix(self.metadata_path.suffix + ".tmp")
        self.faiss.write_index(self._index, str(temporaries[0]))
        self.faiss.write_index(self._centroid_index, str(temporaries[1]))
        self.faiss.write_index_binary(self._binary_index, str(temporaries[2]))
        self.faiss.write_index_binary(self._centroid_binary_index, str(temporaries[3]))
        metadata_tmp.write_text(json.dumps(self._metadata(), indent=2), encoding="utf-8")
        for temporary, target in zip(temporaries, targets, strict=True):
            os.replace(temporary, target)
        os.replace(metadata_tmp, self.metadata_path)

    def load(self) -> None:
        required = [
            self.path,
            self.centroid_path,
            self.binary_path,
            self.centroid_binary_path,
            self.metadata_path,
        ]
        if not all(path.is_file() for path in required):
            raise SearchIndexMismatchError(
                "FAISS hybrid index files are missing",
                reason=SearchIndexMismatchError.MISSING_FILES,
            )
        metadata = json.loads(self.metadata_path.read_text(encoding="utf-8"))
        expected = {
            "scoring_version": self.scoring_version,
            "model_key": self.model_key,
            "dimension": self.dimension,
            "normalization": "l2",
            "index_type": self._index_descriptor(),
            "simhash_bits": self.config.simhash_bits,
            "simhash_seed": self.config.simhash_seed,
            "profile_mode": self.profile_mode,
        }
        for key, value in expected.items():
            if metadata.get(key) != value:
                if key == "profile_mode":
                    raise SearchIndexMismatchError(
                        f"FAISS profile mode differs: index '{metadata.get(key)}' "
                        f"!= configured '{value}'",
                        reason=SearchIndexMismatchError.PROFILE_MODE,
                    )
                if key == "scoring_version":
                    raise SearchIndexMismatchError(
                        f"FAISS metadata mismatch for {key}: {metadata.get(key)!r} != {value!r}",
                        reason=SearchIndexMismatchError.METADATA,
                    )
                raise SearchIndexMismatchError(
                    f"FAISS metadata mismatch for {key}: {metadata.get(key)!r} != {value!r}",
                    reason=SearchIndexMismatchError.MODEL_CONFIG,
                )
        # The file reads and metadata checks above are pure; everything below
        # swaps live index state, so it takes the same lock every other mutator
        # holds. Without it a concurrent search can observe a half-swapped index.
        with self._lock:
            self._index = self.faiss.read_index(str(self.path))
            self._centroid_index = self.faiss.read_index(str(self.centroid_path))
            self._binary_index = self.faiss.read_index_binary(str(self.binary_path))
            self._centroid_binary_index = self.faiss.read_index_binary(
                str(self.centroid_binary_path)
            )
            profile_count = int(metadata.get("profile_count", 0))
            sub_center_count = int(metadata.get("sub_center_count", 0))
            if (
                self._index.ntotal != metadata.get("reference_count")
                or self._centroid_index.ntotal != profile_count + sub_center_count
            ):
                raise SearchIndexMismatchError("FAISS index content does not match metadata")
            self._sub_center_by_id = {
                int(identifier): item["speaker_id"]
                for identifier, item in metadata.get("sub_centers", {}).items()
            }
            sub_centers_by_speaker: dict[str, list[np.ndarray]] = {}
            for identifier, speaker_id in self._sub_center_by_id.items():
                vector = np.asarray(self._centroid_index.reconstruct(identifier), dtype=np.float32)
                sub_centers_by_speaker.setdefault(speaker_id, []).append(vector)
            profiles: list[SpeakerProfile] = []
            for identifier, item in metadata["profiles"].items():
                internal_id = int(identifier)
                profiles.append(
                    SpeakerProfile(
                        internal_id=internal_id,
                        speaker_id=item["speaker_id"],
                        display_name=item.get("display_name"),
                        embedding=np.asarray(
                            self._centroid_index.reconstruct(internal_id), dtype=np.float32
                        ),
                        model_key=self.model_key,
                        dimension=self.dimension,
                        reference_count=int(item.get("reference_count", 1)),
                        normalized=True,
                        sub_centers=sub_centers_by_speaker.get(item["speaker_id"], []),
                    )
                )
            references: list[SpeakerReference] = []
            for identifier, item in metadata["references"].items():
                internal_id = int(identifier)
                references.append(
                    SpeakerReference(
                        internal_id=internal_id,
                        speaker_internal_id=int(item["speaker_internal_id"]),
                        speaker_id=item["speaker_id"],
                        display_name=item.get("display_name"),
                        embedding=np.asarray(
                            self._index.reconstruct(internal_id), dtype=np.float32
                        ),
                        model_key=self.model_key,
                        dimension=self.dimension,
                        audio_sha256=item["audio_sha256"],
                        source_name=item["source_name"],
                        recording_id=item.get("recording_id"),
                        channel_index=int(item.get("channel_index", 0)),
                        speech_duration_seconds=float(item.get("speech_duration_seconds", 1.0)),
                        vad_activity_ratio=float(item.get("vad_activity_ratio", 1.0)),
                        clipping_ratio=float(item.get("clipping_ratio", 0.0)),
                        quality_score=float(item.get("quality_score", 1.0)),
                        active=True,
                    )
                )
            self.set_catalog(profiles, references)
            self.revision = int(metadata.get("catalog_revision", 0))
