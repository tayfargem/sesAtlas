# Known limitations and open technical debt

This file collects the application's **still valid** open technical debt and limitations in
one place, with context. The list of unfinished work is in `docs/plans/TODO.md`; the history
of resolved findings lives in git history; the code and module documents are the authority
for implementation details.

Status verified: 0.106.2 working tree (2026-10-16); re-verified after the rate-limiter,
error-shape, watchdog and warm-worker changes of 0.89.4–0.91.0, and the multi-job
scheduling changes. The per-release history of
earlier checks lives in git.

## Security and data governance

- `api.auth_required`, `api.rate_limit_requests` and `api.cors_origins` configure the API
  security controls; they are off in the default demo profile. Browser session-cookie
  authentication and role enforcement do not exist yet. Because the Docker image can bind to
  `0.0.0.0`, the application must not be exposed to an untrusted network directly; it should
  run behind a reverse proxy or a private-network boundary.
- `api.allow_local_file_dialog` defaults to `true` for desktop convenience; it must be turned
  off on untrusted setups. Local path access is limited to the `api.allowed_data_roots`
  (default `data/`) whitelist.
- Erasure is a manual, per-speaker workflow (soft delete → review → purge via
  `POST /v1/speakers/{id}/purge`); there is no scheduled retention policy and no
  encryption-at-rest. Request audit logging, the identity-decision audit trail
  (`data/audit/decisions.jsonl`) and speaker-deletion verification exist, but the
  biometric data retention policy and the legal/operational governance between systems
  still need to be added.
- SQLite source migration copies only the compatible centroid profiles of the active model;
  it does not carry the reference embedding or the quality history. This should be labelled
  a "profile copy/transfer" (for the semantics see `docs/architecture/architecture.md`). A
  full transfer requires copying the speaker/profile/reference/sample tables in a
  transaction with model and checksum validation.

## Architecture and concurrency

- `api/app.py` is now only the composition root (`ServiceState`, middlewares, lifespan,
  `include_router` calls); the `/v1/*` routes live in topical `api/routers/` modules and read
  their state from `app.state`. Splitting the Benchmark/DataSource/Configuration application
  services further is a later maintenance task.
- The data-source registry uses a SQLite control plane and an in-process `RLock`; this
  security and concurrency boundary must be re-evaluated in a multi-worker deployment.
- `JobManager` runs multiple concurrent slots with a persistent `JobStore`: one catalog
  writer (benchmark or enrollment) plus up to `api.max_concurrent_jobs` shared one-shot jobs
  (analysis, TTS, STT), each with progress, pause/resume, cancel and terminal error/result
  snapshots. Catalog mutations are gated against the writer (pause → mutate → resume for an
  accepted-risk benchmark, fail-fast for enrollment). UI jobs start with `BackgroundTasks`;
  there is no external queue, no post-restart worker claim mechanism and no distributed lock.
  Heavy JSON API jobs still run as synchronous requests. Execution parallelism is bounded by
  the warm-child pool (`api.inference_workers`); native thread budgets are not divided per
  child, so a saturated pool can oversubscribe the CPU budget (documented tradeoff).
- Enrollment is not covered by the subprocess inference isolation: `/v1/enrollment`,
  `/v1/enrollment/recording`, the GSM enrollment endpoints, the WebSocket emotion branch
  and the live stream run VAD + embedding in the API process, so a native crash there
  takes the worker down (the analysis endpoints survive the same crash in a child). The
  residual risk and mitigations are documented in
  [../interface/api-and-ui.md](../interface/api-and-ui.md); routing these routes through
  the executor is tracked in `docs/plans/TODO.md`.
- On Windows each logical inference worker shows up as **two** OS processes:
  `.venv\Scripts\python.exe` is a launcher shim that re-executes the base interpreter
  (`Python312\python.exe`) with an identical command line. Killing the shim also terminates
  the interpreter it spawned (launcher job object), so the executor's `kill()` semantics
  hold; process-count monitoring must count `api.inference_workers`, not the doubled OS
  process number.

## Search and matching

- Learned binary codes instead of random SimHash (triplet loss / product quantization),
  automatic tuning of the hybrid/evidence weights with validation data (optuna /
  scikit-optimize), and a learned non-linear fusion for the reference/centroid evidence
  (logistic/MLP) should be evaluated.
## Call center (tracked)

- Validating the `analysis_window_seconds` recommendation (120–180 s) against real call
  recordings.
- A separate audio analysis module for transfer/counter detection.

## Configuration

- The existing `config/application-*.yaml` names stay stable (base-plus-overrides model).
  Moving the profiles under `profiles/` is considered for the next major release with a
  deprecation window; the directory layout alone does not justify breaking the documented
  paths.

## Testing and observability

- Integration tests for incompatible models and corrupt-vector import were added.
- A benchmark temp-file cleanup error test was added.
- Playwright responsive-shell, legacy-redirect and source → enroll → analyze smoke tests
  were added.
- Request-ID ↔ benchmark/enrollment job-ID correlation and structured audit logging were
  added.

## Research and experiment (requires real data)

Domain calibration, folder-benchmark data leakage, stereo-threshold measurement, a richer
quality measure, window sampling, Hybrid ablation and SER frame-level fusion were not moved
into the default behaviour. For the detailed risk list and the recommended verification
matrix: [docs/operations/benchmark-and-datasets.md](benchmark-and-datasets.md).
