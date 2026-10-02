# Plan: remediate the 2026-10-02 project audit

Status: in progress (stages land one commit each; completed stages are removed from here)
Audit scope: full-tree review of `0.82.0`/`0.82.1` — core packages, `sa_app`, tests, docs,
scripts, configuration. Findings below are only the items this plan executes; anything not
listed here was judged fine as-is, or is already tracked elsewhere.

## Stage 1 — quick wins (`fix`) — landed in `0.82.4`, except the `app.py` row

| Fix | Site |
|---|---|
| ~~Docker image launches the deleted `speaker_recognition` package~~ | `Dockerfile` CMD — fixed |
| Unbounded `await upload.read()` before the size check lets a client exhaust RAM before the 413 | `app.py` `save_batch_upload`, manifest/mapping reads in `_run_batch_enrollment` — fixed with the Stage 2 commit |
| ~~CLI imports `serialize`/`processing_payload` from `sa_app.api.app`, constructing the whole FastAPI app per CLI call~~ | `cli/main.py` — fixed (imports from `sa_app.api.serializers`) |
| ~~Advanced-settings form coerces a missing text field to `""`~~ | `ui/advanced_settings.py` — fixed (missing non-checkbox key is rejected) |
| ~~`logging.save_intermediate_results` / `save_embeddings` read by no code yet recommended by a doc~~ | fixed: removed from `base.yaml` and the doc; schema section kept as a documented deprecated placeholder so saved configurations load, and the dead switches are withheld from the admin form |
| ~~Duplicate `## [0.80.2]` CHANGELOG entries~~ | fixed in `0.82.3` |
| ~~`INSTALL.md`/`install_project.py` point at a nonexistent `system-requirements.txt`~~ | fixed |
| ~~README says "Requires Python 3.12"~~ | fixed |

## Stage 2 — concurrency (`fix`) — landed in the next release

- ~~Async JSON routes call the blocking inference executor inline~~ — fixed: `/v1/embed`,
  `/v1/verify`, `/v1/identify`, `/v1/diarize`, `/v1/process`, `/v1/emotion`,
  `/v1/transcribe`, both `/v1/enrollment` paths and both `/v1/analysis/batch` bodies now
  run their blocking work through `run_in_threadpool`.
- ~~`/v1/stream` never takes a `ServiceState` lease~~ — fixed: the emotion worker and each
  `process` command take a per-operation lease, so an admin config apply can no longer
  close the runtime mid-inference, and an idle stream does not pin the runtime.
- ~~`SpeakerRepository` reads run on the shared SQLite connection without the writers'
  lock~~ — fixed: every read path takes the same reentrant lock as the writers.
- ~~`FaissSearchBackend.load()` swaps index state without `self._lock`~~ — fixed.
- ~~IVF `nprobe` not clamped to the effective `nlist`~~ — fixed in both index builders.
- UI router: `state.apply` (both admin forms), the duplicate merge, the catalog bulk
  actions, the enrollment inventory scan and the filter preview now run their blocking
  work off the event loop (`auto-merge` and the background job runners already did).

## Stage 3 — config and error-contract integrity (`fix`) — item 3 landed; items 1–2 are being implemented by the concurrent session

- `embedding.model` honored only by RedimNet2 — the concurrent session is landing the
  campplus/ecapa model-name mapping in the working tree; left to it to avoid a collision.
- `search/factory.py` substring-matched error classification — same: the concurrent
  session is switching it to typed exceptions.
- ~~`resolve_process_source` picks 404-vs-422 by matching the Turkish substring
  `bulunamadı`~~ — fixed: `SourceNotFoundError` (a `SourcePathError` subclass) marks the
  missing-file case and the call site maps it to 404, every other path error to 422.

## Stage 4 — test and gate quality (`test`/`maint`) — split with the concurrent session

- `make quality` does not run `ruff format --check` although `.githooks/pre-push` does —
  the concurrent session is reworking the Makefile gate; left to it.
- ~~`tests/unit/test_jobs.py` synchronizes on background threads with bare
  `time.sleep(0.3)`~~ — fixed: the workers signal an event on arrival at the checkpoint,
  the stop test needs no sleep at all and the pause test only a 50 ms grace window.
- `sa_app/benchmark/emotion.py` and `diarization.py` metrics tests — the concurrent
  session landed its own `tests/unit/test_benchmark_metrics.py`; not duplicated here.

## Deferred (conflict or owner decision — not executed by this plan)

- **Phase 5b router split** — owned by [api-router-split.md](api-router-split.md); also the
  module-level `app = create_app()` import side effect is intertwined with it (uvicorn's
  entry point). The CLI half of that finding is fixed in Stage 1.
- **`AGENTS.md` repository map** still describes `src/api/` and the deleted shim — the file
  is being edited by a concurrent session, so it is left untouched here.
- **`api.auth_required` lockout of the operator UI**, rate-limiter ordering, per-IP dict
  growth — needs an owner decision on the auth model (browser session vs exempted `/ui/*`).
- **Error-response shape unification** (`{"error", "detail"}` vs FastAPI `{"detail"}`) and
  the Turkish/English mix in JSON details — an API contract change.
- **CWD-relative defaults** (`.gui-local.json`, `config/base.yaml`, `reports/…`) — a
  deployment-behavior change.
- **Warm worker pool** for the subprocess inference executor — an architecture change.
- Pre-existing dead code (`sa_stt/types.py`, `_top_indices`, `HUMAN_TAG`/`ROBOT_TAG`,
  unreachable guards, legacy `float` union in `SpeakerVerifier`) — repo rule: report, do not
  delete.
- Larger refactors noted by the audit: cross-package duplication (waveform slicing, overlap
  resolution, numpy/faiss search mirroring), synthetic-reference replacement on
  `add_or_update`, composition-root config mutation, the global simhash cache, job-slot
  wedging watchdog, `JobStore` connection closing, diarizer gap-bridging merge.
