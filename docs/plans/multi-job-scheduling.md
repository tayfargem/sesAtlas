# Multi-job scheduling and catalog-mutation gating – implementation plan

> [!NOTE]
> Delivered in 0.102.0. The shipped behaviour is documented in
> [../interface/api-and-ui.md](../interface/api-and-ui.md) (jobs, endpoints, error codes),
> [../architecture/architecture.md](../architecture/architecture.md) and
> [../operations/known-limitations.md](../operations/known-limitations.md); this file is
> kept as the decision record.

## Purpose

The API allows exactly one heavy job at a time: `JobManager` is a single-slot registry and
every heavy path (`run_inference`, enrollment, benchmark) funnels through `begin()`, which
raises `JobBusyError` → `409 JOB_BUSY` when occupied. The goal is:

1. **One long job** (a benchmark run) and **up to N short one-shot jobs** (single-file
   analysis, TTS, STT) running **concurrently** — concurrency is wanted even at the cost of
   benchmark timing noise (owner decision, 2026-10-15).
2. Real parallel execution for one-shots through a **bounded pool of warm inference
   children** instead of the single process-wide `_pool`.
3. **Catalog-mutation gating**: STT, TTS, identify and emotion tasks never block a catalog
   mutation. A catalog mutation (merge, auto-merge, delete, purge, reference edit, index
   rebuild) while a **benchmark** runs is refused with a warning unless the client explicitly
   accepts the risk — in that case the benchmark is **paused, the mutation applied, and the
   benchmark resumed automatically**. Mutations during an **enrollment** job fail fast.

## Decisions (owner, 2026-10-15)

| Question | Decision |
|---|---|
| Benchmark vs one-shots | Always concurrent (timing contamination accepted) |
| Catalog mutation policy | STT/TTS/identify/emotion never block it; benchmark blocks unless `acceptBenchmarkRisk` is set (pause → mutate → resume); enrollment blocks (fail-fast) |
| Execution | Bounded pool of warm children (`api.inference_workers`) |
| API surface | New endpoints only; `GET /v1/jobs/active` keeps its single-primary shape |

## Model

Two independent constraints replace the single slot:

- **Machine concurrency** — bounded by the warm-child pool and `api.max_concurrent_jobs`.
  No job class owns the machine.
- **Catalog writer slot** — at most one *catalog-writing* job (benchmark or enrollment)
  runs at a time. Readers (analysis) and catalog-independent jobs (TTS, STT) are never
  blocked by it, per the owner decision.

### Job classes

| Kind | Class | Catalog access |
|---|---|---|
| benchmark | writer | freezes catalog/index for its duration |
| enrollment batch / recording / from-source | writer | writes catalog + index |
| catalog mutations (merge, auto-merge, bulk delete/restore, delete, purge, reference remove, index rebuild) | short writer | writes catalog + index |
| single-file analysis / identify / verify / process / emotion | shared | reads catalog (never blocks a mutation) |
| TTS, STT | shared | none |

Scheduling policy in `JobManager.begin`:

- At most **1 writer** job at a time (`JobBusyError` naming the writer).
- Up to **`api.max_concurrent_jobs`** shared jobs (default 5); excess raises
  `JobLimitError` → `429 TOO_MANY_JOBS`.
- Writer + shared may run together (benchmark concurrent with one-shots).

### Catalog-mutation gate

A catalog mutation endpoint asks the gate for permission:

| Active writer job | Mutation behaviour |
|---|---|
| none | proceed |
| benchmark, `acceptBenchmarkRisk=false` | `409 BENCHMARK_ACTIVE` with the risk warning |
| benchmark, `acceptBenchmarkRisk=true` | pause benchmark at its next `checkpoint()`, wait for the yield, mutate, resume benchmark |
| enrollment (or another mutation) | `409 CATALOG_BUSY` fail-fast |

The pause→mutate→resume handshake reuses `JobHandle.checkpoint()`: the handle exposes a
yielded flag set while the owning thread is actually blocked in `checkpoint()`, so the
mutation never overlaps an in-flight inference. The wait is bounded by
`api.catalog_maintenance_timeout_seconds` (degrades to `409`).

`acceptBenchmarkRisk` is an explicit flag on the merge/auto-merge JSON body and a query
parameter on the body-less mutation endpoints (delete, purge, rebuild, restore, bulk).

## Changes by file

- `src/sa_app/api/jobs.py` — multi-slot registry: `_handles` dict, `job_class` on
  `begin`/`JobHandle`, `finish(job_id)`, `get(job_id)`, `snapshots()`, `snapshot()` keeps
  returning a primary (writer first, else newest), per-handle wedge reaping, `JobLimitError`.
- `src/sa_app/api/inference_executor.py` — `_WorkerPool` (bounded free-list + semaphore,
  per-worker idle/command/fingerprint recycling) replacing the module-global `_pool`;
  `api.inference_workers` bounds live children.
- `src/sa_app/api/catalog_gate.py` (new) — the mutation gate: writer-slot check,
  benchmark pause/continue handshake, `CatalogBusyError` (code `CATALOG_BUSY` or
  `BENCHMARK_ACTIVE`).
- `src/sa_app/api/routers/speakers.py` — mutation endpoints request the gate; risk flag
  plumbed through.
- `src/sa_app/api/exception_handlers.py` — `CatalogBusyError` → 409, `JobLimitError` → 429.
- `src/sa_app/api/runtime.py`, `routers/analysis.py`, `routers/enrollment.py`,
  `api/benchmark_runs.py`, `routers/ui.py` — call sites pass `job_class` and
  `finish(handle.job_id)`.
- `src/sa_app/api/routers/analysis.py` — new endpoints `GET /v1/jobs/active/all` and
  `POST /v1/jobs/{jobId}/pause|resume|stop`; legacy endpoints unchanged.
- `src/sa_app/config/assembly.py`, `config/base.yaml` — `api.inference_workers`,
  `api.max_concurrent_jobs`, `api.catalog_maintenance_timeout_seconds`.
- UI — job strip and jobs context render every active job (not only the primary);
  busy text names the blocking job; the merge form surfaces the benchmark-risk warning.
- Docs — `api-and-ui.md`, `known-limitations.md`, `architecture.md`, `ui-standard.md`,
  `configuration.md`.

## Not in scope

- Routing enrollment endpoints through the inference executor (existing TODO item).
- Dividing `detect_thread_budget` per child: with concurrency allowed by design, native
  libraries may oversubscribe cores; the OS scheduler degrades gracefully. Documented as a
  known tradeoff instead.
- A persistent `queued` job state: when the pool is saturated, accepted jobs wait inside
  `run_inference` and report `running` at 0 items.

## Verification

- `make test-unit` green; new unit tests: class/limit matrix, writer-slot exclusion,
  merge blocked without the risk flag, merge pauses+resumes a benchmark with it,
  enrollment fail-fast, pool checkout/recycle bounds, per-job endpoints, multi-slot wedge
  reaping.
- Existing `JOB_BUSY` assertions updated: the busy error now appears only for writer
  conflicts and pool saturation, not for a second one-shot job.
- `make lint format type-check coverage` — `docs/operations/COVERAGE.md` and the per-file
  guard must not regress.

---

## Phase 2: Multi-writer concurrency, intra-job parallelism, and CUDA batching (2026-10-16)

### Goals

1. **Multi-job processing (3–4+ concurrent writer and shared jobs)**:
   - Remove the single-writer bottleneck (`max_writer_jobs=1`) in `JobManager` and replace it
     with a configurable `api.max_writer_jobs` (default `4`, configurable `1..32`) alongside
     `api.max_concurrent_jobs` (`max_shared_jobs`) and a dedicated `JobManager.submit` worker
     pool.
   - Update `CatalogGate` to inspect all active writer jobs (`writer_handles()`), refusing
     mutations when any enrollment job is active and pausing/resuming all active benchmarks when
     `acceptBenchmarkRisk=true`.
   - Render all concurrently active jobs live on `/ui/jobs`, `/ui/enroll`, and `/ui/analyze`
     without overwriting running job cards on subsequent form submissions.
2. **Intra-job parallel processing & full CUDA utilization**:
   - Thread-local `SileroVoiceActivityDetector` model cache + CUDA device support, and a
     thread-safe `SherpaOnnxDiarizer` instance pool with `provider="cuda"` (when available) and
     `num_threads` configuration so concurrent threads never serialize on a single lock.
   - True variable-length CUDA tensor batching in `CampPlusEmbedder.embed_batch`,
     `EcapaEmbedder.embed_batch`, and `RedimNet2Embedder.embed_batch` honoring
     `embedding.batch_size`, plus `Emotion2VecEmotionAnalyzer.predict_batch` and FAISS GPU
     index support (`search.faiss.use_gpu`).
   - Intra-job parallel execution (`api.intra_job_workers`, `enrollment.workers`) across files
     and speakers in `EnrollmentService.enroll`, `enroll_batch`, `enroll_owner_batch`,
     `analyze_gsm_folder`, `run_analysis_batch`, and `run_benchmark`, with deferred single-pass
     index rebuild at batch completion.

### Incremental delivery plan

1. **Part 1**: Plan documentation, configuration (`api.max_writer_jobs`, `api.intra_job_workers`,
   `enrollment.workers`), `JobManager` multi-writer capacity + `submit` executor, and
   `CatalogGate` multi-writer support.
2. **Part 2**: UI multi-job live rendering (`/ui/jobs`, `/ui/enroll`, `/ui/analyze`) and
   concurrency settings in `/ui/settings`.
3. **Part 3**: Thread-local `SileroVoiceActivityDetector` and pooled `SherpaOnnxDiarizer` with
   CUDA execution provider support.
4. **Part 4**: True variable-length CUDA batching for `CampPlusEmbedder`, `EcapaEmbedder`,
   `RedimNet2Embedder`, `Emotion2VecEmotionAnalyzer.predict_batch`, and `FaissSearchBackend`
   GPU index transfer.
5. **Part 5**: Intra-job parallel processing across `EnrollmentService`, `enroll_batch`,
   `enroll_owner_batch`, `analyze_gsm_folder`, `run_analysis_batch`, and `run_benchmark`.
6. **Part 6**: Deterministic unit/integration tests for multi-job concurrency, intra-job
   parallelism, and CUDA batching, plus documentation and coverage verification.

