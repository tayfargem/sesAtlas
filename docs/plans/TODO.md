# Open items

When an item is done, remove it in the same commit.

This list holds only work that is genuinely still open. Resolved decisions live with the
feature they belong to, not here; the deferrals that closed the old decision-gated and
security sections are recorded in `docs/operations/known-limitations.md` and
`docs/architecture/configuration.md`.

## Maintenance

- [ ] Route the remaining enrollment surfaces through the inference executor (Option B,
      whole operation in the child): the writer jobs `/v1/enrollment/batch`,
      `/v1/enrollment/recording`, `/v1/enrollment/gsm-enroll` and
      `/v1/data-sources/{source_id}/enroll`, plus `/v1/stream` and the WS emotion branch.
      `/v1/enrollment` (0.116.16), `/v1/process/enroll` (0.117.4) and
      `/v1/enrollment/gsm-analyze` (0.117.6) are done. The writer jobs need progress hand-back;
      the streaming surfaces need a channel-mode protocol extension.
- [ ] Stage cache (two-speaker plan C4): key `identify_metrics`,
      `detected_speaker_clips`, `diarize`, `embed_query` on `(file sha256, config
      fingerprint)` so the same file is not re-VADed/re-diarized from scratch; bounded and
      service-scoped (no global state).

## Matching quality — needs a labelled validation set

- [ ] Tune the hybrid metric and evidence weights. Gate: a labelled validation corpus
      (paired same/different-speaker trials with ground truth) that is not the benchmark
      manifest, so tuning cannot overfit the reported scores.
- [ ] Select the default embedding model by comparison (campplus / redimnet2 / ecapa) on
      the labelled corpus. Gate: the same labelled corpus, covering Turkish / telephony.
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
