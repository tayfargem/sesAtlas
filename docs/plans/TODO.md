# Open items

When an item is done, remove it in the same commit.

## Maintenance

- [ ] Route the enrollment endpoints (`/v1/enrollment`, `/v1/enrollment/recording`, GSM,
      WS emotion, `/v1/stream`) through the inference executor so a native crash cannot
      take down the API worker.
- [ ] Compact the advanced settings form and add a field filter.
- [ ] Review DeepSeek feedback.
- [ ] Decide what happens to retained audio when a speaker is merged away.
- [ ] Decide the default for `enrollment.store_reference_audio`.
- [ ] Stop mutating the shared configuration at the composition root (`state.apply`).
- [ ] Decide the fate of the pre-existing dead code (`sa_stt/types.py`, `_top_indices`, `HUMAN_TAG`/`ROBOT_TAG`, unreachable guards, the legacy `float` union in `SpeakerVerifier`).
- [ ] Cover `sa_speaker/embedding/redimnet2.py`: it imports torch lazily, so it is reachable
      only from `tests/integration`. Add an integration test for the redimnet2 embedding
      path or an explicit coverage exclusion; until then it is the only real
      `PRE_EXISTING_GAPS` entry in `tests/unit/test_coverage_completeness.py`.

## Decision-gated

- [ ] Netgsm call queue — gated: is a recording-folder source sufficient?
- [ ] File-vs-file comparison — gated: is single-file analysis enough?
- [ ] Antalia 1 TTS — [tts.md](tts.md)
- [ ] Re-enrollment in centroid mode — gated: should the new centroid replace the stored voice evidence or accumulate with it?
- [ ] CWD-relative defaults (`.gui-local.json`, `config/base.yaml`, `reports/…`) — gated: should they resolve against an install root?

## Security

- [ ] Role-based access control beyond the shared bearer token.
- [ ] Upload/retention policy with hard delete.
- [ ] Encryption at rest for the catalog and reference vectors.
- [ ] Decide the operator UI's auth model — the bearer-token middleware locks browser sessions out of `/ui/*`.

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
