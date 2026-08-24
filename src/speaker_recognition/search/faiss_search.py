import json
import os
from collections.abc import Sequence
from pathlib import Path
from threading import RLock

import numpy as np

from speaker_recognition.config.models import SearchConfig
from speaker_recognition.domain.models import QueryEmbeddingSet, SpeakerProfile, SpeakerReference
from speaker_recognition.exceptions import (
    EmbeddingDimensionMismatchError,
    ModelUnavailableError,
    SearchIndexMismatchError,
)
from speaker_recognition.matching import simhash_codes
from speaker_recognition.utils.normalization import normalize_l2_batch

from .base import CandidateSearchBackend


class FaissSearchBackend(CandidateSearchBackend):
    scoring_version = 2

    def __init__(
        self,
        path: Path,
        model_key: str,
        dimension: int,
        config: SearchConfig | None = None,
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
        self.revision = 0
        self._lock = RLock()

    def _new_float_index(self):
        return self.faiss.IndexIDMap2(self.faiss.IndexFlatIP(self.dimension))

    def _new_binary_index(self):
        return self.faiss.IndexBinaryIDMap2(
            self.faiss.IndexBinaryFlat(self.config.simhash_bits)
        )

    @staticmethod
    def _float_similarity(score: float, metric: str) -> float:
        if metric == "l2":
            return 1.0 - float(np.sqrt(max(0.0, 2.0 - 2.0 * score))) / 2.0
        if metric == "hybrid":
            return (score + 1.0) / 2.0
        return score

    def _collect_float_hits(
        self,
        index,
        queries: np.ndarray,
        count: int,
        metric: str,
        id_to_speaker: dict[int, str],
        score_sums: dict[str, float],
        weight_sums: dict[str, float],
        query_weights: np.ndarray,
    ) -> None:
        if index.ntotal == 0:
            return
        values = normalize_l2_batch(queries)
        scores, identifiers = index.search(values, min(count, index.ntotal))
        for row_idx, (row_scores, row_ids) in enumerate(zip(scores, identifiers, strict=True)):
            w = float(query_weights[row_idx])
            for score, identifier in zip(row_scores, row_ids, strict=True):
                speaker_id = id_to_speaker.get(int(identifier))
                if speaker_id is not None:
                    value = self._float_similarity(float(score), metric)
                    score_sums[speaker_id] = score_sums.get(speaker_id, 0.0) + value * w
                    weight_sums[speaker_id] = weight_sums.get(speaker_id, 0.0) + w

    def _collect_binary_hits(
        self,
        index,
        queries: np.ndarray,
        count: int,
        id_to_speaker: dict[int, str],
        score_sums: dict[str, float],
        weight_sums: dict[str, float],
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
                speaker_id = id_to_speaker.get(int(identifier))
                if speaker_id is not None:
                    value = 1.0 - float(distance) / self.config.simhash_bits
                    score_sums[speaker_id] = score_sums.get(speaker_id, 0.0) + value * w
                    weight_sums[speaker_id] = weight_sums.get(speaker_id, 0.0) + w

    def _candidate_speakers(self, query: QueryEmbeddingSet, metric: str) -> list[str]:
        with self._lock:
            reference_speakers = {
                identifier: item.speaker_id for identifier, item in self._references_by_id.items()
            }
            profile_speakers = {
                item.internal_id: item.speaker_id for item in self._profiles_by_speaker.values()
            }
            centroid_weights = np.ones(1, dtype=np.float32)
            if metric == "hybrid":
                cos_score_sums: dict[str, float] = {}
                cos_weight_sums: dict[str, float] = {}
                ham_score_sums: dict[str, float] = {}
                ham_weight_sums: dict[str, float] = {}
                self._collect_float_hits(
                    self._index,
                    query.windows,
                    self.config.reference_top_k,
                    "cosine",
                    reference_speakers,
                    cos_score_sums,
                    cos_weight_sums,
                    query.weights,
                )
                self._collect_float_hits(
                    self._centroid_index,
                    query.centroid.reshape(1, -1),
                    self.config.centroid_top_k,
                    "cosine",
                    profile_speakers,
                    cos_score_sums,
                    cos_weight_sums,
                    centroid_weights,
                )
                self._collect_binary_hits(
                    self._binary_index,
                    query.windows,
                    self.config.reference_top_k,
                    reference_speakers,
                    ham_score_sums,
                    ham_weight_sums,
                    query.weights,
                )
                self._collect_binary_hits(
                    self._centroid_binary_index,
                    query.centroid.reshape(1, -1),
                    self.config.centroid_top_k,
                    profile_speakers,
                    ham_score_sums,
                    ham_weight_sums,
                    centroid_weights,
                )
                all_speakers = set(cos_score_sums) | set(ham_score_sums)
                best: dict[str, float] = {}
                for speaker_id in all_speakers:
                    cos_mean = cos_score_sums.get(speaker_id, 0.0) / max(
                        cos_weight_sums.get(speaker_id, 1.0), 1e-10
                    )
                    ham_mean = ham_score_sums.get(speaker_id, 0.0) / max(
                        ham_weight_sums.get(speaker_id, 1.0), 1e-10
                    )
                    best[speaker_id] = (
                        self.config.hybrid.cosine_weight * ((cos_mean + 1.0) / 2.0)
                        + self.config.hybrid.hamming_weight * ham_mean
                    )
            else:
                score_sums: dict[str, float] = {}
                weight_sums: dict[str, float] = {}
                if metric in {"cosine", "l2"}:
                    self._collect_float_hits(
                        self._index,
                        query.windows,
                        self.config.reference_top_k,
                        metric,
                        reference_speakers,
                        score_sums,
                        weight_sums,
                        query.weights,
                    )
                    self._collect_float_hits(
                        self._centroid_index,
                        query.centroid.reshape(1, -1),
                        self.config.centroid_top_k,
                        metric,
                        profile_speakers,
                        score_sums,
                        weight_sums,
                        centroid_weights,
                    )
                elif metric == "hamming":
                    self._collect_binary_hits(
                        self._binary_index,
                        query.windows,
                        self.config.reference_top_k,
                        reference_speakers,
                        score_sums,
                        weight_sums,
                        query.weights,
                    )
                    self._collect_binary_hits(
                        self._centroid_binary_index,
                        query.centroid.reshape(1, -1),
                        self.config.centroid_top_k,
                        profile_speakers,
                        score_sums,
                        weight_sums,
                        centroid_weights,
                    )
                best = {
                    sid: score_sums[sid] / max(weight_sums.get(sid, 1.0), 1e-10)
                    for sid in score_sums
                }
            return [
                speaker_id
                for speaker_id, _ in sorted(best.items(), key=lambda item: (-item[1], item[0]))[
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
        for reference in selected_references:
            if reference.model_key != self.model_key or reference.dimension != self.dimension:
                raise EmbeddingDimensionMismatchError(
                    "Profile or reference is incompatible with the FAISS index"
                )
        with self._lock:
            selected_references = self._set_catalog(selected_profiles, selected_references)
            self._index = self._new_float_index()
            self._centroid_index = self._new_float_index()
            self._binary_index = self._new_binary_index()
            self._centroid_binary_index = self._new_binary_index()
            if selected_references:
                vectors = normalize_l2_batch(
                    np.stack([item.embedding for item in selected_references])
                )
                ids = np.asarray([item.internal_id for item in selected_references], dtype=np.int64)
                self._index.add_with_ids(vectors, ids)
                self._binary_index.add_with_ids(
                    simhash_codes(vectors, self.config.simhash_bits, self.config.simhash_seed),
                    ids,
                )
            if selected_profiles:
                centroids = normalize_l2_batch(
                    np.stack([item.embedding for item in selected_profiles])
                )
                ids = np.asarray([item.internal_id for item in selected_profiles], dtype=np.int64)
                self._centroid_index.add_with_ids(centroids, ids)
                self._centroid_binary_index.add_with_ids(
                    simhash_codes(
                        centroids, self.config.simhash_bits, self.config.simhash_seed
                    ),
                    ids,
                )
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

    def _metadata(self) -> dict:
        return {
            "scoring_version": self.scoring_version,
            "model_key": self.model_key,
            "dimension": self.dimension,
            "normalization": "l2",
            "index_type": "flat_ip+binary_flat",
            "simhash_bits": self.config.simhash_bits,
            "simhash_seed": self.config.simhash_seed,
            "reference_count": int(self._index.ntotal),
            "vector_count": int(self._index.ntotal),
            "profile_count": int(self._centroid_index.ntotal),
            "catalog_revision": self.revision,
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
            raise SearchIndexMismatchError("FAISS hybrid index files are missing")
        metadata = json.loads(self.metadata_path.read_text(encoding="utf-8"))
        expected = {
            "scoring_version": self.scoring_version,
            "model_key": self.model_key,
            "dimension": self.dimension,
            "normalization": "l2",
            "index_type": "flat_ip+binary_flat",
            "simhash_bits": self.config.simhash_bits,
            "simhash_seed": self.config.simhash_seed,
        }
        for key, value in expected.items():
            if metadata.get(key) != value:
                raise SearchIndexMismatchError(
                    f"FAISS metadata mismatch for {key}: {metadata.get(key)!r} != {value!r}"
                )
        self._index = self.faiss.read_index(str(self.path))
        self._centroid_index = self.faiss.read_index(str(self.centroid_path))
        self._binary_index = self.faiss.read_index_binary(str(self.binary_path))
        self._centroid_binary_index = self.faiss.read_index_binary(
            str(self.centroid_binary_path)
        )
        if (
            self._index.ntotal != metadata.get("reference_count")
            or self._centroid_index.ntotal != metadata.get("profile_count")
        ):
            raise SearchIndexMismatchError("FAISS index content does not match metadata")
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
                    embedding=np.asarray(self._index.reconstruct(internal_id), dtype=np.float32),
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
        self._set_catalog(profiles, references)
        self.revision = int(metadata.get("catalog_revision", 0))
