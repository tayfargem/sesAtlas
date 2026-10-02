# Open items

**The live task list.** One checkbox per open item; an item is removed from this file in the
same commit that finishes it, and the git history is the record of what it was.

An item that needs more than a line of reasoning graduates into a plan file beside this one —
[tts.md](tts.md) and [api-router-split.md](api-router-split.md) started that way.

Nothing here describes current behaviour; if an item disagrees with the code, the code is
right and the item is stale.

## Maintenance

- [ ] **Phase 5b — split `api/app.py` into routers.** Design and per-router rules:
  
      [api-router-split.md](api-router-split.md).

- [ ] **Merged-away speakers leave orphaned retained audio.** `merge_speakers` deletes the
  
      speaker row but nothing removes `paths.enrollment/<hash>/`, so a wrong merge is
      currently irreversible on disk and the folders accumulate. Needs a decision: delete on
      merge, keep with a retention window, or keep forever as an undo record.

- [ ] **Decide the default for `enrollment.store_reference_audio`.** It ships `false`, so the
  
      catalog's listen-and-judge duplicate merge has no audio to play, and turning it on only
      helps *future* enrolments — already-enrolled speakers have no stored copy. The default is
      a storage-footprint call, not a code change.

- [ ] **Surface *which* extraction parameters a mismatch covers.** `compare_configs` in
      `src/sa_speaker/config.py` already returns the differing parameter names and
      `speaker_references.extraction_config` already stores the full dict, but nothing in the
      application calls it: it is exercised only by `tests/unit/test_config_fingerprint.py`.
      `/v1/speakers/config-status` reports *that* a speaker is mismatched and
      `/v1/coherence` raises a `CONFIG_MISMATCH` issue, so the operator is told to re-enrol
      without being told which embedding-affecting parameters moved (9 in a default
      configuration, up to 13 once `analysis_window_*` and `mono_merge` are set) and has to
      diff the YAML by hand. Wire `compare_configs` into `config-status` (a
      `mismatchedParams` map keyed by speaker) and show it on the catalog badge.

## Decision-gated (backend contracts, not screens)

Both are inherited from the retired UI adoption plan and need an owner answer before any design work, because each is a new backend contract rather than a screen.

- [ ] **Netgsm call queue — gated.** There is no Netgsm ingestion today, only CLI-level GSM
  
      folder analysis. A call queue implies a new ingestion path, a new persistence concept
      and a "new call arrived" notification. *Gate question:* is Netgsm a hard source
      requirement, or is pointing a source at a recording folder sufficient? The latter is
      already implemented and would remove this item.

- [ ] **File-vs-file comparison — gated.** `identify`/`verify` compare a query against
  
      enrolled profiles; there is no file-vs-file endpoint. *Gate question:* worth the new
      contract, or is single-file analysis enough?

TTS is gated separately in [tts.md](tts.md). Browser authentication is recorded as
deliberately absent in `docs/interface/ui-standard.md` §4.

## Security and data governance

Context and the delivered half live in
[`docs/operations/known-limitations.md`](../operations/known-limitations.md) § *Güvenlik ve
veri yönetişimi*; the deployed API boundary is `docs/interface/api-and-ui.md` § *Güvenlik
sınırı*. Do not restate that here.

- [ ] Role-based access control beyond a single shared bearer token.
- [ ] Upload/retention policy with hard delete.
- [ ] Encryption at rest for the catalog and reference vectors.

## Matching quality research

- [ ] Tune the hybrid cosine/hamming weights and the reference/centroid evidence weights
  
      against a labelled validation set (optuna or scipy search) instead of hand-set values.

- [ ] Replace the fixed reference/centroid evidence blend with a learned non-linear combiner
  
      (logistic regression or a small MLP) calibrated per metric.

- [ ] Replace the hand-picked `simhash_codes` binary codes with learned codes (triplet loss or
  
      product quantisation) so they stop approximating the embedding by hand.

## Analysis and quality validation

These need a real-data matrix, so they are research tasks rather than code tasks.

- [ ] Validate the `analysis_window_seconds` recommendation (120–180 s) against real call
  
      recordings.

- [ ] Dedicated voice-analysis module for transfer / answer-machine detection.

- [ ] Domain calibration.

- [ ] Folder-level benchmark leakage.

- [ ] Stereo thresholding.

- [ ] A richer quality measure.

- [ ] Window sampling.

- [ ] Hybrid-metric ablation.

- [ ] Frame-level SER aggregation.

- [ ] VAD alternatives (FireRedVAD, EEND-VC, VBx, PLDA).
