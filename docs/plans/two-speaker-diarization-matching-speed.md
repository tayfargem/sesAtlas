# Two-speaker diarization, matching consistency and speed — implementation plan

## Goal

In the call-center profile (`config/application-callcenter.yaml`: mono downmix + diarization) a two-speaker recording sometimes misses the second speaker or matches them incorrectly. Targets:

1. Maximise second-speaker detection, measurably.
2. Make similarity scores and MATCH / UNKNOWN decisions consistent, reproducible and calibrated.
3. Cut end-to-end time at equal accuracy.

> [!IMPORTANT]
> **Status (2026-10-16, 0.103.x).** Phases 0–3 and phase-4 items C2/C3/C5 are delivered — the
> measurement harness (`0.98.0`), multi-speaker refinement + S-norm cohort normalisation + batched
> query embedding (`0.99.0`), and the candidate rerank matrix and diarization-intersection
> optimisations (`0.98.1`). A3's forced two-cluster rerun was redesigned: re-clustering runs only
> when the detected count exceeds `max_speakers`, and the merge/split decision is validated by
> embeddings (`src/sa_core/diarization/refine.py`). C4 (stage cache) is now delivered: the re-query
> methods share one bounded, service-scoped decode/VAD/diarization cache keyed by `(file sha256,
> config fingerprint)` in `speaker_engine.py`. Still open: C6 (Simhash key — partly; the cache is
> now sample-scoped and bounded) and the phase-3 ablation decisions (hybrid
> weights, default embedding model), tracked in `docs/plans/TODO.md` under "Matching quality".
> "No tuning without measurement" still applies.

## Current pipeline (summary)

```mermaid
flowchart LR
  A[load_audio] --> B["preprocess: resample, tail 180s"]
  B --> C["streams: energy_select mono"]
  C --> D[Silero VAD]
  C --> E["Sherpa diarization - all streams"]
  D --> F["VAD ∩ diarization"]
  E --> F
  F --> G[resolve_overlaps]
  G --> H["embed_group per label: 3s windows, max 6"]
  H --> I["search: candidates, score_speaker rerank"]
  I --> J["decide_identity: threshold + margin"]
```

## Root causes (verified in code at plan time)

### A. The second speaker is lost

| # | Finding | Evidence | Effect |
|---|---|---|---|
| A1 | If every segment of a label falls below `min_segment_seconds=1.0`, `embedding_windows` raises `ValueError` → `NoSpeechDetectedError` fires for the **whole file**, losing the first speaker's result too. | `src/sa_speaker/speaker_engine.py`, `src/sa_speaker/embedding/windowing.py` | A second speaker giving short answers ("evet", "hayır") drops out, or the file errors. |
| A2 | Diarization's `min_duration_on=0.3` / `min_duration_off=0.5` are hard-coded; the clustering threshold is a single constant (0.5). | `src/sa_core/diarization/sherpa_diarizer.py`, `config/base.yaml` | On 8 kHz telephony the second speaker can collapse into one cluster; not tunable (AGENTS.md: typed config). |
| A3 | With `min_speakers=2`, a single detected cluster **forces a two-cluster rerun**; the fake split is unverified and the whole model runs twice. | `src/sa_core/diarization/sherpa_diarizer.py`, `src/sa_core/diarization/refine.py` | One person split in two (phantom second speaker) plus double runtime. |
| A4 | No step merges over-split clusters or verifies separation; the diarizer (ERes2Net) and matching (CAM++) use different embedding spaces, and labels are defined independently. | `speaker_engine.process_with_tracks` | One identity can get two labels, or the real second person is missed. |
| A5 | `energy_select` takes the louder channel each second; while both sides talk, or when one channel is noisy, the weak side is clipped, with discontinuities at one-second boundaries, and channel information is dropped. | `src/sa_core/audio/preprocessor.py` | A weak-side second speaker may never reach VAD / diarizer. |
| A6 | `max_query_windows=6`, and window selection is quality-blind `np.linspace` subsampling. | `src/sa_speaker/embedding/windowing.py` | The sparse speaker's best segment may not be chosen. |

### B. Inconsistent similarity

| # | Finding | Evidence |
|---|---|---|
| B1 | `hybrid = 0.8·(cos+1)/2 + 0.2·hamming` compresses cosine differences ~0.4×; `min_top1_top2_margin=0.05` and threshold 0.7 correspond to roughly 0.12 in cosine, causing needless `INSUFFICIENT_MARGIN`. Hamming is a random projection — a weak metric per the docs — and the weights are untuned. | `src/sa_speaker/matching.py`, `src/sa_speaker/identification.py`, `config/base.yaml` |
| B2 | Labels are decided **independently**: two labels may MATCH the same identity; there is no one-to-one assignment. | `process_with_tracks` loop |
| B3 | No S-norm / cohort normalisation; calibration is optional (`require_calibration=false`). | `src/sa_speaker/calibration.py`, `src/sa_speaker/cohort.py` |
| B4 | The number and positions of query windows depend on query duration, so one person's score shifts from recording to recording; variance is not measured. | `windowing.py`, `_aggregate_matrix` |
| B5 | The default embedding is `campplus_cn_common` (a Chinese model); no comparison data against redimnet2 / ecapa for Turkish / telephony. | `config/base.yaml` |

### C. Performance

| # | Finding | Evidence |
|---|---|---|
| C1 | The second diarization pass in A3. | `sherpa_diarizer.py` |
| C2 | `score_speaker` rebuilds the reference matrix and **hamming codes** per candidate with `np.stack` (the precomputed index codes are unused), and retrieval computes the same scores again. | `src/sa_speaker/matching.py`, `src/sa_speaker/search/numpy_search.py` |
| C3 | `intersect_diarization` is O(n·m); `resolve_overlaps` is O(B·n). | `src/sa_core/diarization/postprocess.py` |
| C4 | `identify_metrics`, `detected_speaker_clips`, `diarize` and `embed_query` rerun VAD + diarization from scratch for the same file. | `speaker_engine.py` — delivered (stage cache, bounded, per-engine) |
| C5 | One embedding batch per label; could be a single batch. | `_embed_group` |
| C6 | `SimhashCoder`'s cache key is `vector.tobytes()`, expensive on large matrices. | `src/sa_speaker/matching.py` |

## Decisions

- **Diarization approach.** Keep the sherpa pipeline and add **embedding-validated refinement**
  on top; only if the target metrics are not met, build a VAD → window-embedding (CAM++) →
  clustering pipeline. pyannote.audio (HF access / GPU, heavy dependency) is not proposed for now.
- **Insufficient-speech behaviour.** When a label has too little speech, return
  `decision="UNKNOWN", reason="INSUFFICIENT_SPEECH"` for that label instead of failing the whole
  file (backward-compatible; consumers see the new `reason`). *Delivered.*
- **Hybrid metric default.** If the phase-3 ablation shows hamming adds nothing, the default
  metric / weights change and the **existing calibration artifact and thresholds become invalid**
  (re-run `scripts/calibrate_threshold.py`). *Open.*

## Open questions

1. **Labelled data:** real two-speaker call recordings (ideally RTTM, otherwise "how many / who is
   enrolled")? Failing that, start from synthetic two-speaker mixtures built from the
   single-speaker recordings under `data/local` (telephone codec via
   `scripts/make_telephone_variant.py`) and validate once real data arrives.
2. **Second speaker's identity:** enrolled in the catalog (e.g. a `{phone}_cc` operator persona)
   or an unknown customer? The one-to-one assignment (B2) and the UNKNOWN policy depend on this.
3. **Targets:** proposed speaker-count accuracy ≥ 95 %, DER ≤ 15 %, end-to-end time ≥ 35 % below
   baseline. Different thresholds?

## Delivered vs open

**Delivered:** the phase-0 measurement harness, the phase 1–2 diarization / windowing refinements, the phase-3 matching work (cohort normalisation, one-to-one assignment, batched query embedding) and
the phase-4 C2/C3/C5 speed work, plus the C4 stage cache (per-engine, bounded, keyed by `(file sha256, config fingerprint)`) — see the status note above.

**Open** (tracked in `docs/plans/TODO.md`): C6 Simhash key; and the phase-3 ablations — hybrid / cosine / hamming weights, margin and threshold on a calibrated scale, and the embedding-model
comparison (campplus / redimnet2 / ecapa).

## Verification

- `make test-unit`, `make lint`, `make format`, `make type-check`, `make coverage`.
- Per phase, a before/after metric table from
  `scripts/evaluate_two_speaker.py --manifest <manifest> --report reports/two-speaker-<phase>.json`;
  no regression against baseline before committing.
- Performance refactors ship old-==-new equivalence tests (`rtol=1e-6`).
- Manual: a few real two-speaker calls in `/ui` — speaker count, labels, score / decision
  consistency, duration; run the same file five times and check bit-identical scores.

## Risks

- A synthetic mixture does not fully represent a real call → results stay preliminary until real
  data arrives.
- Changing hybrid / hamming invalidates the calibration (see Decisions).
