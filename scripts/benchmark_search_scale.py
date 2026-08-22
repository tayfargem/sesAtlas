import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from speaker_recognition.config.models import SearchConfig
from speaker_recognition.domain.models import SpeakerProfile, SpeakerReference
from speaker_recognition.matching import query_from_vector
from speaker_recognition.search.faiss_search import FaissSearchBackend
from speaker_recognition.utils.normalization import normalize_l2, normalize_l2_batch


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthetic hybrid search scale benchmark")
    parser.add_argument("--speakers", type=int, default=5_000)
    parser.add_argument("--references", type=int, default=100_000)
    parser.add_argument("--dimension", type=int, default=192)
    parser.add_argument("--queries", type=int, default=100)
    parser.add_argument("--index", default="reports/scale-search.faiss")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    if args.references < args.speakers:
        raise SystemExit("references must be greater than or equal to speakers")

    rng = np.random.default_rng(args.seed)
    centroids = normalize_l2_batch(
        rng.standard_normal((args.speakers, args.dimension), dtype=np.float32)
    )
    owners = np.arange(args.references, dtype=np.int64) % args.speakers
    reference_vectors = normalize_l2_batch(
        centroids[owners]
        + 0.12
        * rng.standard_normal((args.references, args.dimension), dtype=np.float32)
    )
    profiles = [
        SpeakerProfile(
            index + 1,
            f"S{index:05d}",
            None,
            centroids[index],
            "scale",
            args.dimension,
            int(np.sum(owners == index)),
            True,
        )
        for index in range(args.speakers)
    ]
    references = [
        SpeakerReference(
            index + 1,
            int(owner) + 1,
            f"S{int(owner):05d}",
            None,
            reference_vectors[index],
            "scale",
            args.dimension,
            f"hash-{index}",
            f"{index}.wav",
            f"R{index}",
            0,
            3.0,
            1.0,
            0.0,
            1.0,
            True,
        )
        for index, owner in enumerate(owners)
    ]
    config = SearchConfig(
        metric="hybrid",
        reference_top_k=200,
        centroid_top_k=50,
        max_candidate_speakers=100,
    )
    backend = FaissSearchBackend(Path(args.index), "scale", args.dimension, config)
    build_start = perf_counter()
    backend.rebuild(profiles, 1, references)
    build_seconds = perf_counter() - build_start

    selected = rng.integers(0, args.references, size=args.queries)
    latencies = []
    correct = 0
    candidate_hits = 0
    for reference_index in selected:
        query = normalize_l2(
            reference_vectors[reference_index]
            + 0.04 * rng.standard_normal(args.dimension, dtype=np.float32)
        )
        start = perf_counter()
        result = backend.search(query, 5, "hybrid")
        latencies.append((perf_counter() - start) * 1000)
        candidate_pool = backend._candidate_speakers(query_from_vector(query), "hybrid")
        expected = f"S{int(owners[reference_index]):05d}"
        candidate_hits += int(expected in candidate_pool)
        correct += int(bool(result) and result[0].speaker_id == expected)
    report = {
        "speakers": args.speakers,
        "references": args.references,
        "dimension": args.dimension,
        "queries": args.queries,
        "buildSeconds": build_seconds,
        "top1Accuracy": correct / args.queries,
        "candidateRecallAt100": candidate_hits / args.queries,
        "targetCandidateRecallAt100": 0.999,
        "passesCandidateRecallTarget": candidate_hits / args.queries >= 0.999,
        "p50Ms": float(np.percentile(latencies, 50)),
        "p95Ms": float(np.percentile(latencies, 95)),
        "p99Ms": float(np.percentile(latencies, 99)),
        "targetP95Ms": 200.0,
        "passesLatencyTarget": float(np.percentile(latencies, 95)) < 200.0,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
