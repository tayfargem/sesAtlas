# Plan: remediate the 2026-10-02 project audit

Status: in progress (stages land one commit each; completed stages are removed from here)
Audit scope: full-tree review of `0.82.0`/`0.82.1` — core packages, `sa_app`, tests, docs,
scripts, configuration. Findings below are only the items this plan executes; anything not
listed here was judged fine as-is, or is already tracked elsewhere.

## Stage 1 — quick wins (`fix`)

| Fix | Site |
|---|---|
| Docker image launches the deleted `speaker_recognition` package → `ModuleNotFoundError` | `Dockerfile` CMD |
| Unbounded `await upload.read()` before the size check lets a client exhaust RAM before the 413 | `app.py` `save_batch_upload`, manifest/mapping reads in `_run_batch_enrollment` |
| CLI imports `serialize`/`processing_payload` from `sa_app.api.app`, so every CLI call constructs the whole FastAPI app, `jobs.db` and a temp dir | `cli/main.py` (import from `sa_app.api.serializers`) |
| Advanced-settings form coerces a missing text field to `""`, contradicting its own docstring | `ui/advanced_settings.py` `_coerce` |
| `logging.save_intermediate_results` / `save_embeddings` are defined, shipped in `base.yaml`, read by no code, yet recommended by a doc | `sa_core/config/models.py`, `config/base.yaml`, `docs/architecture/configuration.md` |
| Duplicate `## [0.80.2]` CHANGELOG entries | `CHANGELOG.md` |
| `INSTALL.md`/`install_project.py` point at a nonexistent `system-requirements.txt` | both files |
| README says "Requires Python 3.12" while the project supports 3.11+ | `README.md` |

## Stage 2 — concurrency (`fix`)

- Async JSON routes call the blocking inference executor inline (`/v1/embed`, `/v1/verify`,
  `/v1/identify`, `/v1/diarize`, `/v1/process`, `/v1/emotion`, `/v1/transcribe`,
  `/v1/enrollment`); `/v1/stream`'s websocket already proves the `run_in_threadpool` pattern.
  Wrap the blocking calls.
- `/v1/stream` never takes a `ServiceState` lease (HTTP middleware does not run for
  websockets), so an admin config `apply` can close the runtime mid-inference. Hold a lease
  for the connection lifetime.
- `SpeakerRepository` reads run on the shared SQLite connection without the writers' lock —
  dirty reads and cross-thread transaction commits. Lock reads too.
- `FaissSearchBackend.load()` swaps index state without `self._lock` while every other
  mutator holds it. Take the lock.
- IVF `nprobe` is not clamped to the effective `nlist`, so a small catalog can build an
  index faiss rejects. Clamp it.

## Stage 3 — config and error-contract integrity (`fix`)

- `embedding.model` is honored only by RedimNet2; campplus/ecapa hardcode their model IDs
  and silently ignore the typed knob. Pass the config value through, keeping the current IDs
  as defaults.
- `search/factory.py` decides rebuild-vs-fail by matching English substrings of `ValueError`
  messages raised elsewhere. Raise/inspect the typed `SearchIndexMismatchError` instead.
- `resolve_process_source` picks 404-vs-422 by matching the Turkish substring `bulunamadı`
  in a `SourcePathError`. Type the distinction on the exception instead.

## Stage 4 — test and gate quality (`test`)

- `make quality` does not run `ruff format --check` although `.githooks/pre-push` does, so a
  commit can pass the documented gate and be rejected at push. Add a `format` target and
  include it in `quality`.
- `tests/unit/test_jobs.py` synchronizes on background threads with bare `time.sleep(0.3)`.
  Replace with events/conditions.
- `sa_app/benchmark/emotion.py` and `diarization.py` (metrics code) have zero tests. Add
  unit tests.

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
