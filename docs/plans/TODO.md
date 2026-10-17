# Open items

When an item is done, remove it in the same commit.

This list holds only work that is genuinely still open. Resolved decisions live with the
feature they belong to, not here; the deferrals that closed the old decision-gated and
security sections are recorded in `docs/operations/known-limitations.md` and
`docs/architecture/configuration.md`.

## Maintenance

- [ ] Route the enrollment endpoints (`/v1/enrollment`, `/v1/enrollment/recording`, GSM,
      WS emotion, `/v1/stream`) through the inference executor so a native crash cannot
      take down the API worker. Gate: the owner picks the routing design first — *embed in
      the child, persist in the parent* (enrollment writes stay in the API process, only the
      VAD/embedding step moves; needs the parent's repository and in-memory index to accept
      externally computed vectors) versus *whole operation in the child* (the child owns the
      write, the parent reloads the catalog/index afterward; needs a write path and result
      hand-back across the six endpoints, plus a channel-mode protocol extension for
      `/v1/stream` and the WS emotion branch).
- [ ] Execute the GUI/implementation refinement plan's remaining phases —
      [refinement-gui-dedup.md](refinement-gui-dedup.md): the import staging core (Phase 2.5)
      and the remaining template deduplication (Phase 2).

## Matching quality — needs a labelled validation set

- [ ] Tune the hybrid metric and evidence weights. Gate: a labelled validation corpus
      (paired same/different-speaker trials with ground truth) that is not the benchmark
      manifest, so tuning cannot overfit the reported scores.
- [ ] Replace the fixed reference/centroid blend with a learned combiner. Gate: the same
      labelled corpus, large enough to fit and hold out a combiner without leaking per-speaker
      identity.
- [ ] Replace the hand-picked `simhash_codes` with learned codes. Gate: the labelled corpus
      plus a training pipeline for the code model (triplet loss / product quantization).

## Analysis validation — needs real call recordings

- [ ] Validate the `analysis_window_seconds` recommendation on real call recordings. Gate: a
      real call set with known identity labels, longer than the 120–180 s window.
- [ ] Transfer / answer-machine detection module. Gate: real recordings containing transfer
      and answering-machine segments, labelled.
- [ ] Domain calibration. Gate: field audio from the target deployment domain.
- [ ] Folder-level benchmark leakage. Gate: a dataset whose folders share speakers across
      train/test, to measure the leakage.
- [ ] Stereo thresholding. Gate: real stereo call recordings with per-channel ground truth.
- [ ] Richer quality measure. Gate: labelled segment-quality annotations.
- [ ] Window sampling. Gate: the same real call set as the window-length validation.
- [ ] Hybrid-metric ablation. Gate: the labelled matching corpus.
- [ ] Frame-level SER aggregation. Gate: frame- or segment-labelled emotion recordings.
- [ ] VAD alternatives (FireRedVAD, EEND-VC, VBx, PLDA). Gate: the real call set plus the
      candidate runtimes; compare only after the data exists.
