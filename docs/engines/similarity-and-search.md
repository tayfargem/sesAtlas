# Similarity scoring and vector search

Status verified: 0.130.2 working tree (2026-12-03)

## Cosine similarity

For two embeddings the cosine similarity is:

```text
cos(x, y) = (x · y) / (||x||₂ ||y||₂)
```

When the vectors are pre-normalized with L2, `||x||₂ = ||y||₂ = 1` and the formula reduces to the `x · y` inner product. This is why NumPy and FAISS perform the same underlying computation.

Although the theoretical range is `[-1, 1]`, the practical distribution of speaker embedding scores depends on the model and the data domain. A `0.92` does not mean "92% correct" or "92% confidence".
The `92.0 score` on the web screen is only a readability presentation of `0.9200 × 100`; the raw score is shown alongside it.

The official FAISS documentation likewise recommends normalizing the vectors first and using `METRIC_INNER_PRODUCT` for cosine search: [FAISS metric and distance
documentation](https://github.com/facebookresearch/faiss/wiki/MetricType-and-distances).

## L2 normalization

`utils/normalization.py` rejects zero vectors and returns `float32` unit vectors. Normalization is applied to:

- registered profiles,
- the query embedding,
- segment/reference centroids,
- vectors added to the NumPy matrix and to FAISS.

These repetitions are defensive: an adapter bug must not corrupt the score space.

## The three similarity metrics

`search.metric` selects how a query is compared against catalog vectors: `cosine` compares the float embeddings directly, `hamming` compares a compact binary sketch, and `hybrid` — the default — combines both complementary views.

**Cosine** is the primary signal: the inner product of the L2-normalized float vectors, exact in both backends.

**Hamming** compares a compact binary sketch of the embeddings instead of the floats.

**Hybrid** blends cosine and hamming; the construction is described below.

L2 distance itself is no longer a selectable `search.metric`, but it is still scored for the analysis screen's multi-metric comparison (`identify` with all metrics, `identify_metrics` in `sa_speaker/speaker_engine.py`), where the distance is mapped back to a similarity through `search.l2_transform` (see "Alternative scorers").

### SimHash binary codes

Every embedding is also converted to a binary representation: it is projected onto a fixed matrix of `search.simhash_bits` (256) random Gaussian hyperplanes — generated from `search.simhash_seed`
(default `1701`), so the same vector always produces the same code across processes and restarts — and the sign of each projection becomes one bit. The result is a 256-bit code per vector
(`simhash_codes` in `sa_speaker/matching.py`).

The binary code is a lossy sketch of the embedding: comparing codes is cheap, FAISS indexes them natively in binary indexes, and the sign pattern is less sensitive to small perturbations of individual
dimensions. The price is granularity — vectors that land on the same side of every hyperplane become indistinguishable — which is why hamming alone is a weak metric and serves as the secondary signal.

Hamming similarity is the fraction of agreeing bits, in `[0, 1]`:

```text
hamming = 1 − (Hamming distance / simhash_bits)
```

### The hybrid score

Cosine lives in `[-1, 1]` and hamming in `[0, 1]`, so cosine is first mapped onto the same scale and the two are mixed with configurable weights:

```text
hybrid_score = cosine_weight × ((cosine + 1) / 2) + hamming_weight × hamming
```

Defaults are `search.hybrid.cosine_weight = 0.8` and `search.hybrid.hamming_weight = 0.2` (they must sum to 1). The float view carries most of the discriminative power; the binary view contributes a
robust, cheap-to-verify second opinion. Tuning the weights and the evidence weights against a labelled validation set is an open item
([../operations/known-limitations.md](../operations/known-limitations.md)); replacing the hand-picked random projections with learned codes is tracked there too.

Both backends evaluate the same formula. The FAISS backend keeps two physical indexes — the float index and a binary index over the SimHash codes — and when one metric's neighbours are missing for a
reference (an approximate-index miss), the other metric's mean is used alone on a comparable scale (`hybrid_retrieval_score`). The NumPy backend computes both metrics from the exact matrices, so the
two backends can deviate slightly in edge cases; the multi-window parity test pins top-1 and score convergence.

## NumPy backend

Profiles are held in a matrix and the query is computed as:

```python
scores = normalized_profile_matrix @ normalized_query
```

Scores are ordered with a stable descending sort. It gives exact results, needs no extra dependency and is simple for small/medium PoC catalogs. It is rebuilt from the SQLite profiles on every service
start.

## FAISS backend

The default layout uses `IndexFlatIP + IndexIDMap2`:

- `IndexFlatIP`: exact inner-product search over all vectors
- `IndexIDMap2`: preserves the SQLite `int64` internal IDs
- four data files per model — `.faiss` (reference float index), `.centroids` (profile
  centroid index), `.binary` (reference binary codes), `.centroids.binary` (centroid binary
  codes) — all written through atomic temporary-file exchange
- the `.json` metadata sidecar carries the model key, dimension, metric, normalization,
  index type, vector/sub-centre counts, profiling mode (`profile_mode`) and
  `catalog_revision`; `scoring_version=3`
- in sub-center mode, every profile's sub-centres are added to the centroid index with
  negative IDs

The `scoring_version=3` above versions the **retrieval index format** (what the on-disk index contains and how it is queried). It is a different counter from the calibration artifact's
`scoringVersion` (3, aligned with the retrieval counter when S-norm cohort normalization entered the calibration scope in 0.99.0; artifacts written before that carry 2 and are re-calibrated), which
versions the **threshold-calibration fingerprint** (windowing, evidence weights, simhash parameters, the L2 transform, rerank depth, calibration profiles). The two are checked at different moments — index compatibility
at every search, calibration compatibility at engine startup — and are bumped independently, so they can drift apart again.

`search.faiss.index_type` takes three values; the binary side follows the float selection:

| `index_type` | float index | binary index | Behaviour |
|---|---|---|---|
| `flat_ip` (default) | `IndexFlatIP` | `IndexBinaryFlat` | exact, current format |
| `ivf_flat` | `IndexIVFFlat` (IP) | `IndexBinaryIVF` | approximate; `nlist` clusters, `nprobe` clusters probed per query |
| `hnsw` | `IndexHNSWFlat` (IP) | `IndexBinaryFlat` | approximate; graph-based |

For approximate types, `nlist` is clamped to the catalog size, and a rebuild with no data to add falls back to a flat placeholder because approximation would be meaningless. IVF-backed indexes enable
the direct map after add so `load()` can read vectors back (`reconstruct`). The `index_type` is written to the metadata; when the configuration changes, the on-disk index reports the mismatch with
`SearchIndexMismatchError` and is rebuilt under `search.on_mismatch=rebuild` with the new type. Hybrid scoring stays the same; approximate indexes only narrow candidate selection (recall).

At startup, if the SQLite revision and profile count disagree, `search.on_mismatch=fail` raises; with `rebuild` selected, the index is rebuilt from the compatible SQLite profiles only. When
`profile_mode` differs from the mode the on-disk index was built for (for example a centroid→sub_center transition), the index is rebuilt the same way. Sub-centres added later are read back with
`centroid_index.reconstruct` and order is preserved (no partial rewrite is needed).

The FAISS documentation states that `IndexFlatIP` is exact cosine search on normalized vectors: [FAISS index types](https://github.com/facebookresearch/faiss/wiki/Faiss-indexes).

## Candidate retrieval and evidence rerank

Both backends use a **weighted average** (not a max) when determining candidate speakers, which limits the risk of a single outlier window corrupting the ranking. Retrieval asks the backend for up to
`search.reference_top_k` reference vectors and `search.centroid_top_k` centroid vectors per query, and at most `search.max_candidate_speakers` candidate speakers survive. The survivors are those with
the highest combined candidate score; ties break by speaker id, so the truncation is deterministic for a given catalog.

Both backends share one combined candidate formula:

```text
ref_term(speaker) = weighted window average of that speaker's best references
cen_term(speaker) = the centroid column's score (sub-center mode: the best sub-centre score)
candidate_score   = w_ref × ref_term + w_cen × cen_term
```

`w_ref` / `w_cen` are the `search.reference_evidence_weight` and `centroid_evidence_weight` settings, so candidate ranking shares the same evidence weights as the `score_speaker` rerank formula.

In sub-center mode (`enrollment.aggregation=sub_center`) the stored sub-centres are added to the centroid index as candidate vectors and merged back into their speaker; the centroid evidence is the
highest score over all of the speaker's sub-centres and the main centroid:

```text
cen_term(speaker) = max(profile_centroid_score, best_sub_center_score)
```

The same formulation is shared inside `score_speaker` through the `sub_centers` parameter: when a profile's sub-centres are provided, each is scored like the main centroid and the maximum is taken.
Separated references produce higher evidence than a single centroid; for profiles that fall back to one centre the result equals centroid mode. FAISS indexes these vectors with negative int64 IDs
(`-(internal_id × 16) − sub_index − 1`) and resolves them to the speaker through the `_sub_center_by_id` mapping; the NumPy backend appends the sub-centre columns to the same matrix.

## Reference quality weights

The `score_speaker` function computes per-reference quality weights:

```text
ref_weight = quality_score × min(speech_duration / D_sat, 1.0) × (1 − clipping_ratio)
             × vad_factor × snr_factor
```

`D_sat` is synchronized directly from `enrollment.duration_saturation_seconds` (the factory writes it into `search.duration_saturation_seconds`); the default is 10 s. Long, clean, high-quality
references carry more weight in the average. `vad_factor` and `snr_factor` blend in the optional `search.vad_activity_weight` (speech-activity ratio) and `search.snr_weight` (SNR, saturating at
`search.snr_saturation_db`) contributions; at weight `0` the existing quality/duration/clipping behaviour is preserved. Per-reference `snr_db` is stored in the database and appears in API responses as
`snrDb`. The weights are normalized to an average of 1 so absolute scores stay on the same scale.

Within `score_speaker`, only each query window's best `search.rerank_top_m` references are averaged (weighted by `ref_weight`), and the window results are averaged with the query window weights — one
outlier window or one weak reference cannot dominate the speaker score. The final score is the evidence blend

```text
score = w_ref × reference_evidence + w_cen × centroid_evidence
```

followed by the Platt calibration of the selected metric. The per-metric components are returned alongside in `SpeakerScore.components`.

## Score calibration

`search.score_calibration` maps raw scores into `[0, 1]` with Platt scaling:

```text
calibrated = 1 / (1 + exp(−(a × score + b)))
```

It is disabled by default. `search.score_calibration.metric_profiles` keeps separate Platt slope/intercept values for the `cosine`, `l2`, `hamming` and `hybrid` metrics; during matching the
calibration of the selected metric is taken from its profile, and the legacy global `enabled`, `sigmoid_a` and `sigmoid_b` fields remain as backward-compatible defaults. These settings are included in
the calibration fingerprint.

## Threshold calibration artifact

`scripts/calibrate_threshold.py` writes `paths.calibration` (default `data/calibration/matching.json`) from a `left_path,right_path,is_same` trials CSV at a target FAR: per-metric EER and target-FAR
thresholds, plus a fingerprint of the scoring configuration (`calibration_scope`, scoring version 3 — windowing, evidence weights, simhash parameters, the L2 transform, rerank depth, calibration profiles). The L2 transform is in the scope because the per-metric thresholds were measured on the score scale that transform produced, so switching it re-invalidates the artifact.

At engine startup `apply_calibration` (`sa_speaker/calibration.py`) loads this artifact: when the fingerprint matches the active configuration and model key, the calibrated target-FAR thresholds
replace the per-metric identification and verification thresholds (the cosine top-level fields are mirrored too, because cosine reads them). The script never rewrites YAML; the artifact is applied at
runtime only. With `search.require_calibration=true` a missing or stale artifact fails startup with `SearchIndexMismatchError`; the default `false` simply skips the application.

## When to use which backend?

| Situation | Recommendation |
|---|---|
| Hundreds / a few thousand profiles, Windows CPU | NumPy or FAISS Flat; both exact |
| Repeatable simple PoC | NumPy |
| On-disk index, stable int64 IDs, growth headroom | FAISS Flat |
| Very large catalog with latency pressure | HNSW or IVF after measurement; approximate-result risk |
| Memory pressure | IVF-PQ / scalar quantization; the quality loss must be measured separately |

## Alternative scorers

- **Euclidean/L2:** monotonically related to cosine on normalized vectors ($\sqrt{2-2\cos}$); cosine is preferred directly in search. The multi-metric analysis comparison still shows the L2 view, mapped to a similarity through `search.l2_transform`: `linear` (`1 − d/2`, the default), `exponential` (`exp(−d)`, sharper separation) or `squared` (`1 − (d/2)²`, punishes large distances more). Both backends apply the same transform to their float hits, so the L2 column does not depend on `search.backend`.
- **PLDA:** can model the speaker embedding distribution; needs training/domain adaptation
  data.
- **Mahalanobis / metric learning:** a learned distance for the domain; overfit risk on a
  poor split.
- **Cohort normalization (Z/T/S-norm):** normalizes the score against cohort speakers; adds
  catalog and compute cost. It is not a separate runtime scorer here: the cohort
  (S-norm) scope already feeds the threshold-calibration fingerprint, which is why the
  artifact's `scoringVersion` moved to 3 when S-norm entered the calibration scope in 0.99.0
  (see "FAISS backend"). A runtime Z/T/S-norm scorer remains an alternative.
- **Calibrated probability:** produced with logistic regression on a separate calibration
  set. Mapping raw cosine directly to a probability is not correct.

## How is the threshold chosen?

The identification default of `0.70` (verification defaults to `0.54`) is only a starting point, and every metric has its own profile
(see [identification-and-verification.md](identification-and-verification.md)). The production threshold must be
determined on a same/different trial manifest for the target domain; the calibration artifact above is the mechanism that carries it into the running service. When telephone, microphone, language or
noise change, the threshold must be measured again.

## Adjustable matching parameters

All matching weights are configurable through YAML:

| Parameter | Default | Description |
|---|---|---|
| `search.hybrid.cosine_weight` | 0.8 | cosine weight in the hybrid metric |
| `search.hybrid.hamming_weight` | 0.2 | hamming weight in the hybrid metric |
| `search.reference_evidence_weight` | 0.75 | reference evidence weight |
| `search.centroid_evidence_weight` | 0.25 | centroid evidence weight |
| `search.rerank_top_m` | 3 | references averaged per query window in `score_speaker` |
| `search.reference_top_k` | 200 | reference vectors requested per query |
| `search.centroid_top_k` | 50 | centroid vectors requested per query |
| `search.max_candidate_speakers` | 100 | candidate ceiling after retrieval |
| `search.duration_saturation_seconds` | 10.0 | reference duration at which the quality weight saturates (synced from `enrollment.duration_saturation_seconds`) |
| `search.simhash_bits` | 256 | SimHash code length in bits (fixed) |
| `search.simhash_seed` | 1701 | SimHash hyperplane seed (deterministic codes) |
| `search.l2_transform` | linear | L2 distance-to-similarity transform (linear/exponential/squared) for the analysis multi-metric comparison |
| `search.vad_activity_weight` | 0.0 | reference speech-activity weight |
| `search.snr_weight` | 0.0 | reference SNR weight |
| `search.snr_saturation_db` | 20.0 | SNR saturation level in dB |
| `search.require_calibration` | false | fail startup when the calibration artifact is missing or stale |
| `search.score_calibration.enabled` | false | Platt scaling calibration |
| `search.score_calibration.sigmoid_a` | 1.0 | Platt scaling slope |
| `search.score_calibration.sigmoid_b` | 0.0 | Platt scaling intercept |
| `search.faiss.index_type` | flat_ip | FAISS index form (flat_ip/ivf_flat/hnsw) |
| `search.faiss.nlist` | 64 | IVFFlat/IndexBinaryIVF cluster count |
| `search.faiss.nprobe` | 4 | IVF clusters probed per query |

Automatic tuning (grid search / Bayesian optimization) is not implemented, but every weight can be tuned by the user against validation data.

## Package boundary

See [README.md](README.md#package-boundary-and-the-speakerengine-facade) for the `sa_speaker` package boundary and the `SpeakerEngine` facade.
