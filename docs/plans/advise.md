# Documentation Review
---

## 0. Previously flagged issues — status in this revision

**Not resolved / partially ✗**
- §1.2 scoring-version mismatch — *worse* in a new way: see §1.2 below.

---

## 1. New conflicts (must fix)

### 1.1 identification-and-verification(1).md contradicts itself on the shipped thresholds
The "Defaults" table still says: cosine 0.70 / l2 0.613 / hamming 0.70 / hybrid 0.82. The new Turkish section "Varsayılan eşiklerin kalibrasyonu" states the **measured new verification defaults** are cosine 0.54 / l2 0.52 / hamming 0.685 / hybrid 0.73. Two different "defaults" for the same keys in one document — an operator cannot tell what `base.yaml` ships.

**Fix:** Update the table (and split identification vs. verification columns, since the Turkish section says they now differ), or mark the table as "pre-calibration fallback values".

Also: this entire section is in **Turkish** while every other document in the set is English. Either translate it or add a note that calibration reports are kept in the operating language — as-is it breaks the doc-set convention.

### 1.2 similarity-and-search(1).md: scoringVersion 2 vs 3 — now contradictory *within the same file*
The new explainer paragraph says the calibration artifact's `scoringVersion` is **3** (aligned with the retrieval counter when S-norm entered the calibration scope in 0.99.0; artifacts written before carry 2). But the "Threshold calibration artifact" section two screens later still says the fingerprint carries *"scoring version 2"*. One of them is stale.

**Fix:** Update the artifact section to "scoring version 3". (This was my §1.2 from round 1 — the added explainer paragraph fixed the *cross-document* confusion but the original sentence was never corrected.)

### 1.3 `app.mode`: configuration.md sets it everywhere, api-and-ui.md says nothing reads it
- api-and-ui.md (Settings endpoints): *"`app.mode` … no code path reads it"* — kept in schema only so old saved configs keep loading.
- configuration.md: every launch equivalent sets `--set app.mode=benchmark`, `--set app.mode=emotion`, `--set app.mode=full`, `--set app.mode=demo`…

If it's a dead key, the documented launch commands are cargo-culting a no-op and operators will believe it selects a profile. **Fix:** either remove `app.mode` from all configuration.md examples, or (if something does read it) correct api-and-ui.md. These two documents state mutually exclusive facts.

### 1.4 `min_speakers` appears in the call-center profile but its semantics vanished from the engine doc
diarization(1).md dropped the old "fewer than `min_speakers` → re-run with minimum cluster count" rule and now says *"Single-pass natural threshold clustering avoids forced over-splitting of solitary speakers"* — `min_speakers` behavior is no longer described anywhere. But configuration.md's call-center profile still ships `min_speakers: 2, max_speakers: 6`. If `min_speakers` is now ignored, the profile entry is dead; if it still does something, the engine doc must say what.

**Fix:** Restore a `min_speakers` bullet in diarization(1).md (or remove it from the profile).

### 1.5 ui-standard.md §8 still lists TTS as out of scope — §6 of the same file says it shipped
- §6 Open decisions: *"(The core text-to-speech screen shipped as `/ui/tts` and is documented in api-and-ui.md)."*
- §8 Delivered scope, "Explicitly outside the UI scope": still lists **"TTS implementation"**.

Internal contradiction in the governing UI document. **Fix:** Remove TTS from the §8 list (verified 0.103.0, i.e. *after* TTS landed at 0.100.0 — this is a stale line, not a historical note).

---

## 2. Factual drift between interface docs

### 2.1 Navigation count: "ten entries" vs 11 rows
ui-standard.md: *"Ten entries"*. api-and-ui.md sidebar table: Workspace, Sources, Enroll, Analyze, Jobs, Catalog, Management + Source analysis + Speech-to-text + Text-to-speech + Emotion = **11**. (README(3) also says "ten hard rules" — see §3.1.) The TTS row was added; the count wasn't.

### 2.2 Endpoint reference gaps in api-and-ui.md
The endpoint table omits `POST /v1/enrollment/gsm-analyze` and `POST /v1/enrollment/gsm-enroll` (both documented in enrollment-and-persistence(1) and exposed to operators). `GET /v1/jobs` and `GET /v1/jobs/{jobId}` exist only in prose, not in the table. Since api-and-ui.md is the declared endpoint reference, these should be rows.

### 2.3 Inference isolation: where does TTS run?
architecture.md's isolation list covers identify/verify/process/diarize/emotion/transcribe/embed (+data-source process) and names the in-process exceptions (enrollment, GSM, recording, WS emotion, /v1/stream). **`/v1/synthesize` appears in neither list.** TTS doc says "The call is non-blocking for the API worker" but never says whether the heavy model runs in a child or in the API process. If it's in-process, a native crash in synthesis takes down the worker — the exact residual-risk class the docs carefully flag for enrollment. **Fix:** State TTS's execution mode explicitly in text-to-speech.md or architecture.md; if in-process, add it to the residual-risk paragraph in api-and-ui.md.

### 2.4 `/v1/process/enroll` missing from the in-process exception list
architecture.md lists `/v1/enrollment`, `/v1/enrollment/recording` and "the GSM enrollment endpoints" as running VAD+embedding in-process. `POST /v1/process/enroll` (enroll a detected speaker from a process result) is also an enrollment path embedding audio, and api-and-ui.md even notes it skips the strict filter/window rules — but it isn't in the exception list. Same for api-and-ui.md's residual-risk paragraph.

---

## 3. Smaller items

1. **"ten hard rules" vs 11** — ui-standard.md §2 lists eleven numbered rules (rule 11, config-screens-derive-from-schema, was added; the "ten" in the §2 heading and README(3) wasn't updated).
2. **`api.max_concurrent_jobs` has no default documented** — referenced in api-and-ui.md and ui-standard.md, but no default value anywhere (contrast with `api.inference_workers: 2`, `api.playback_ttl_seconds: 1800`, etc., which all state defaults).
3. **Undefined knob `duration_weighted_centroid`** — speaker-embeddings(1).md step 4 says *"With `duration_weighted_centroid`, longer segments carry more weight"* — this config key appears nowhere else in the set (no such key in configuration.md). Looks like a leftover from the old config; replace with plain prose.
4. **S-norm tension** — similarity-and-search(1).md says cohort (S-norm) normalization "entered the calibration scope in 0.99.0", yet the Alternative scorers list still presents "Cohort normalization (Z/T/S-norm)" as an unimplemented alternative. Clarify: implemented as fingerprint scope element vs. not a runtime scorer.
5. **`owner` layout config keys missing from configuration.md** — `enrollment.owner_cluster_similarity` (default 0.5) and the `owner` folderLayout value are documented in enrollment-and-persistence(1) and api-and-ui.md, but configuration.md (the config-keys contract) doesn't mention them.
6. **Legacy job-control paths in the newest doc** — enrollment-and-persistence(1) (verified 0.106.1, the freshest doc) still says controls go through `/v1/jobs/pause|resume|stop`; api-and-ui.md documents the per-job `/v1/jobs/{jobId}/pause|resume|stop`. Minor drift.
7. **Benchmark one-liner sets a rule the docs say is ignored** — configuration.md's benchmark commands set `audio.max_duration_seconds=25`, while audio-and-vad(1).md states the duration policy "applies only to speaker enrollment" and benchmark runs `scope="inference"` (whole file). If the override exists to shape the benchmark's *enrollment* phase, say so in a comment; otherwise the example teaches a dead override.

---

## 4. Hygiene: version skew

Verified stamps range from **0.91.1 (2026-10-03)** — architecture.md, audio-and-vad(1), diarization(1), speaker-embeddings(1), speech-emotion-recognition(1), identification-and-verification(1), faiss-index-recovery(1) — to **0.106.1 (2026-10-16)** — enrollment-and-persistence(1). Thirteen days of drift, and several findings above (§1.3, §1.4, §2.3) are exactly the kind of staleness this produces. Recommendation: re-run the verification pass on the seven 0.91.1 docs against the 0.106.x tree, since features referenced as current in 0.103–0.106 docs (owner layout, playback ranges, TTS, purge, per-job controls) may not be reflected in them.

---

## Suggested fix order

1. Reconcile the threshold defaults in identification-and-verification(1).md (§1.1) — it changes operator-facing behavior.
2. Resolve the `app.mode` dead-key conflict between configuration.md and api-and-ui.md (§1.3).
3. Fix the two intra-document contradictions: scoringVersion 2-vs-3 in similarity-and-search(1).md (§1.2), TTS in/out of scope in ui-standard.md (§1.5).
4. Restore `min_speakers` semantics or drop it from the call-center profile (§1.4).
5. Close the isolation/documentation gaps: TTS execution mode, `/v1/process/enroll` in the exception lists (§2.3–2.4).
6. Drift pass: navigation/rule counts, endpoint table rows, `owner` keys in configuration.md, `max_concurrent_jobs` default, then re-verify the 0.91.1 docs.