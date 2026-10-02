# Open items

When an item is done, remove it in the same commit.

## Maintenance

- [ ] Phase 5b: split `api/app.py` into routers — [api-router-split.md](api-router-split.md)
- [ ] Settle the duplicate file name and path in the analyze picker.
- [ ] Compact the advanced settings form and add a field filter.
- [ ] Review DeepSeek feedback.
- [ ] Decide what happens to retained audio when a speaker is merged away.
- [ ] Decide the default for `enrollment.store_reference_audio`.
- [ ] Surface which extraction parameters a config mismatch covers.

## Decision-gated

- [ ] Netgsm call queue — gated: is a recording-folder source sufficient?
- [ ] File-vs-file comparison — gated: is single-file analysis enough?
- [ ] Antalia 1 TTS — [tts.md](tts.md)

## Security

- [ ] Role-based access control beyond the shared bearer token.
- [ ] Upload/retention policy with hard delete.
- [ ] Encryption at rest for the catalog and reference vectors.

## Matching quality

- [ ] Tune the hybrid metric and evidence weights against a labelled validation set.
- [ ] Replace the fixed reference/centroid blend with a learned combiner.
- [ ] Replace the hand-picked `simhash_codes` with learned codes.

## Analysis validation

- [ ] Validate the `analysis_window_seconds` recommendation on real call recordings.
- [ ] Transfer / answer-machine detection module.
- [ ] Domain calibration.
- [ ] Folder-level benchmark leakage.
- [ ] Stereo thresholding.
- [ ] Richer quality measure.
- [ ] Window sampling.
- [ ] Hybrid-metric ablation.
- [ ] Frame-level SER aggregation.
- [ ] VAD alternatives (FireRedVAD, EEND-VC, VBx, PLDA).
