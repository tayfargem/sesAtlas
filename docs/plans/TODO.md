# Open items

Detail for the standing list at `todo.list` in the repository root. `todo.list` is the live
index; this page carries the notes that would not fit in one line. Anything that needs a real
decision record belongs in its own file in this folder instead.

## `sa_app/api/app.py` is still one 2,354-line file

Tracked in `todo.list` as *Phase 5b: split api/app.py into routers*.

`create_app` registers all 69 REST routes as closures over the local `state` object. It works
and is fully covered by the test suite, but it is the last structural item the engine split
left behind: the package move landed in `0.63.5` and the router split did not.

Target layout under `sa_app/api/routers/`, mirroring what `routers/ui.py` already does (a
module-level `APIRouter` that reads runtime state from `request.app.state`):

| Router | Routes |
|---|---|
| `speakers.py` | list, config status, coherence, bulk, merge, duplicates, auto-merge, rename, tag, restore, references, delete reference |
| `enrollment.py` | enroll, enroll batch, enroll record/persona, GSM enroll, data-source enroll |
| `analysis.py` | process, identify, verify, embed, emotion, job control, batch analysis |
| `system.py` | health, ready, version, configuration get/validate/apply/save, embedding models, benchmarks |
| `stt.py` | transcription endpoints and artifacts |
| `sources.py` | data sources, inventory, files, library recordings, path browse/select |
| `playback.py` | upload/retain and serve-by-token |
| `ui.py` | already split — leave alone |

Rules for the work:

- one router per commit, so each is reviewable and revertable on its own;
- no route, request model, response key or status code may change; the contract is frozen;
- `create_app` keeps the middlewares, lifespan, `ServiceState` and the `include_router` calls;
- run `make quality` plus `tests/integration/test_api.py` and `tests/integration/test_ui_smoke.py`
  per router, since those are what exercise the real route table.

## Security and data governance (partially delivered)

Delivered: bearer-token auth (`api.auth_required`), CORS allow-list, request rate limiting,
audit events (`sa_app/api/audit.py`), and reference deletion with centroid re-selection.

Still open: role-based access control beyond a single shared token, an upload/retention
policy with hard delete, and encryption at rest for the catalog and reference vectors.

## Matching quality research

- Tune the hybrid cosine/hamming weights and the reference/centroid evidence weights against a
  labelled validation set (optuna or scipy-based search) instead of the current hand-set values.
- Replace the fixed reference/centroid evidence blend with a learned non-linear combiner
  (logistic regression or a small MLP) calibrated per metric.
- Replace the hand-picked `simhash_codes` binary codes with learned codes (triplet loss or
  product quantisation) so they stop being a hand-tuned approximation of the embedding.

## Analysis and quality validation

These all need a real-data matrix, so they are research tasks rather than code tasks:

- validate the `analysis_window_seconds` recommendation (120–180 s) against real call recordings;
- a dedicated voice-analysis module for transfer / answer-machine detection;
- domain calibration, folder-level benchmark leakage, stereo thresholding, a richer quality
  measure, window sampling, hybrid-metric ablation, frame-level SER aggregation, and
  VAD alternatives (FireRedVAD, EEND-VC, VBx, PLDA).
