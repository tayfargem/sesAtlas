# Search Matching — Remaining Research Improvements

These items require external infrastructure (training data, new dependencies, or non-trivial
engineering). They are deferred from the initial quick-win pass.

---

## a.1.6 Replace random SimHash with learned binary codes

- **Approach:** Use a simple neural network trained to produce binary codes (e.g., via triplet
  loss or product quantization) specifically optimised for speaker verification. This can replace
  `simhash_codes` and improve Hamming search accuracy.
- **Benefit:** Better binary embedding quality, leading to higher recall in Hamming search.
- **Blocker:** Requires training pipeline, embedding dataset, triplet loss implementation.
- **Files:** `src/speaker_recognition/matching.py` (`simhash_codes`), new adapter module.

---

## a.1.7 / a.2.7 Approximate search for scalability (IVF/HNSW)

- **Approach:** In FAISS, replace `IndexFlatIP` with `IndexIVFFlat` or `IndexHNSW` for the float
  index, and `IndexBinaryIVF` for the binary index. Configure appropriate parameters (nlist,
  nprobe) to balance speed and accuracy.
- **Benefit:** Enables the system to scale to millions of references without significant latency
  increase.
- **Blocker:** Requires FAISS index training, parameter tuning, accuracy/speed tradeoff
  measurement, and updates to `FaissConfig.index_type` (currently `Literal["flat_ip"]`).
- **Files:** `src/speaker_recognition/search/faiss_search.py`, `config/models.py` (`FaissConfig`),
  `search/factory.py`.

---

## a.2.5 Auto-tune hybrid and evidence weights

- **Approach:** Perform a grid search or use Bayesian optimisation on a held-out validation set
  to find optimal `cosine_weight`/`hamming_weight` and `reference_evidence_weight`/
  `centroid_evidence_weight`. Store the optimal parameters with the model.
- **Benefit:** Maximises identification accuracy for the specific deployment data.
- **Blocker:** Requires validation dataset (same/different trials), tuning loop, persistence
  of best params. Could use optuna or scikit-optimize.
- **Files:** New `scripts/tune_weights.py` or `src/speaker_recognition/tuning/` module.

---

## a.2.8 Non-linear evidence combination

- **Approach:** Instead of a simple weighted sum, use a small MLP or a logistic regression model
  that takes `reference_evidence` and `centroid_evidence` as input and outputs a final score.
  This can be trained on validation data.
- **Benefit:** Captures complex interactions between the two evidence sources.
- **Blocker:** Requires training a small model on validation data, adds torch or sklearn
  dependency, model serialization/deserialization.
- **Files:** `src/speaker_recognition/matching.py` (`score_speaker`), new combiner module.

---

The latest version of the search and matching logic now includes:

- **Hybrid candidate scoring** that properly combines cosine and Hamming similarities using `hybrid_retrieval_score`.
- **Weighted window averaging** (instead of max) for reference and centroid scores, using query weights.
- **Reference‑quality weighting** in the final reranking, incorporating speech duration, clipping ratio, and quality score.
- **Non‑linear L2‑to‑similarity transforms** (exponential, squared) and a sigmoid **score calibration** step.
- **Caching of SimHash codes** to avoid recomputation.

These improvements make the system more accurate and robust. However, a few **minor issues and potential enhancements** remain:

---

### 1. SimHash cache is not thread‑safe
- **Location:** `matching.py` – global `_simhash_cache` with `_SIMHASH_CACHE_MAX`.
- **Risk:** In a multi‑threaded API context, concurrent writes/reads can cause race conditions (e.g., duplicate insertion, inconsistent state).
- **Fix:** Wrap cache access with a `threading.Lock` or use `functools.lru_cache` (which is thread‑safe in CPython) instead of a manual dict.

---

### 2. Candidate selection still uses `max` over references
- **Observation:** For each speaker, `reference_term` takes the **maximum** similarity over all active references. This makes the system sensitive to a single strong but possibly anomalous reference.
- **Impact:** While the final reranking uses weighted averaging, candidate retrieval could be made more stable by using a robust statistic (e.g., average of top‑n or quantile) instead of `max`.
- **Suggestion:** Consider using the **mean** or a **weighted sum** (based on reference quality) for candidate scoring to better reflect the speaker’s overall similarity.

---

### 3. Exact search remains the only option
- **Both backends** (`numpy` and `faiss`) use brute‑force exact search (`IndexFlatIP`, `IndexBinaryFlat`). For catalogs exceeding ~100 k references, latency becomes prohibitive.
- **Improvement:** Add support for approximate indices (e.g., `IndexIVFFlat`, `IndexHNSW` for floats, and `IndexBinaryIVF` for binary codes) in the Faiss backend, with configurable `nprobe`/`nlist`.

---

### 4. Weighted reference aggregation could include more quality signals
- Currently, `ref_quality` uses `quality_score`, `speech_duration_seconds`, and `clipping_ratio`. Additional signals like `vad_activity_ratio` and `snr` (if available) could be incorporated to further improve weighting.

---

### 5. Potential inefficiency in `_aggregate_matrix`
- The function recomputes the top‑m indices for each metric separately in `score_speaker`. Since the top‑m references are the same regardless of metric (the matrix changes but the number of references is fixed), you could cache the top‑m indices for the reference set and reuse them.
- This is not a correctness issue, only a performance micro‑optimisation.

---

### 6. No fallback when both cosine and Hamming means are missing in hybrid
- In `hybrid_retrieval_score`, if both are `None`, it returns `None`. This is handled in the caller, but it could also return a default (e.g., 0) to avoid a `None` propagation in the scoring pipeline.

---

### 7. Calibration parameters are global, not metric‑specific
- The same sigmoid parameters (`sigmoid_a`, `sigmoid_b`) are applied to all metrics. In practice, different metrics may benefit from separate calibration. Consider making calibration configurable per metric or per profile.

---

## Summary

The remaining points are either minor enhancements or optional scalability features. With the addition of thread‑safe caching and optional approximate indices, the system would be production‑ready for both small and large‑scale deployments.
