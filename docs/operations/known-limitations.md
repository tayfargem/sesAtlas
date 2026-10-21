# Known limitations and open technical debt

This file collects the application's **still valid** open technical debt and limitations in one place, with context. The list of unfinished work is in `docs/plans/TODO.md`; the history of resolved
findings lives in git history; the code and module documents are the authority for implementation details.

Status verified: 0.126.5 working tree (2026-10-21); the inference-isolation and `JobManager` entries were re-checked against the executor-routing and queued-state changes. The security and
data-governance section was re-checked for the resolved decision backlog. The per-release history of earlier checks lives in git.

## Security and data governance

- `api.auth_required`, `api.rate_limit_requests` and `api.cors_origins` configure the API
  security controls; they are off in the default demo profile. The bearer token protects
  `/v1/*` only: the server-rendered operator UI (`/` and `/ui/*`) is exempt, because a browser
  cannot attach the header, so in an authenticated deployment the UI is only as protected as
  the network it runs on. Browser session-cookie authentication and role enforcement do not
  exist yet: role-based access control is deferred until that session model exists, because a
  single-operator install has no roles to assign and the shared token has no identity to hang a
  role on. Because the Docker image can bind to
  `0.0.0.0`, the application must not be exposed to an untrusted network directly; it should
  run behind a reverse proxy or a private-network boundary.
- `api.allow_local_file_dialog` defaults to `true` for desktop convenience; it must be turned
  off on untrusted setups. Local path access is limited to the `api.allowed_data_roots`
  (default `data/`) whitelist.
- Erasure is a manual, per-speaker workflow (soft delete → review → purge via
  `POST /v1/speakers/{id}/purge`). Hard delete **already exists** for biometric data
  (speaker rows, profiles, references, samples and sub-centers) and for temporary material:
  import staging is swept by `api.import_retention_hours` and retained playback by
  `api.playback_ttl_seconds`. What is deliberately **not** built is an automatic *scheduled*
  biometric retention policy and encryption-at-rest for the catalog and reference vectors;
  both are deferred decisions, not oversights — a schedule must match the operator's legal
  retention rules, and encryption-at-rest without key management would give false assurance
  on a single-host deployment. Request audit logging, the identity-decision audit trail
  (`data/audit/decisions.jsonl`) and speaker-deletion verification exist, but the legal and
  operational governance between systems still needs to be agreed before either lands.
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
- `JobManager` runs multiple concurrent slots with a persistent `JobStore`: up to `api.max_writer_jobs`
  catalog writers (benchmarks or enrollments) plus up to `api.max_concurrent_jobs` shared one-shot jobs
  (analysis, TTS, STT), each with progress, pause/resume, cancel and terminal error/result
  snapshots. A shared job that is accepted but waiting for a warm child reports ``queued``
  instead of ``running`` until a worker is acquired (0.118.0). Catalog mutations are gated
  against the running writers (pause → mutate → resume for an accepted-risk benchmark, fail-fast for
  enrollment). UI jobs start with `BackgroundTasks`; there is no external queue, no
  post-restart worker claim mechanism and no distributed lock.
  Heavy JSON API jobs still run as synchronous requests. Execution parallelism is bounded by
  the warm-child pool (`api.inference_workers`); native thread budgets are not divided per
  child, so a saturated pool can oversubscribe the CPU budget (documented tradeoff).
- All enrollment routes and the live stream are now covered by the subprocess inference
  isolation: `/v1/enrollment`, `/v1/enrollment/recording`, `/v1/enrollment/batch`,
  `/v1/enrollment/gsm-enroll`, `/v1/enrollment/gsm-analyze`,
  `/v1/data-sources/{source_id}/enroll` and `/v1/process/enroll` run VAD + embedding in the
  child, and the `WS /v1/stream` emotion branch routes each window through the child as an
  ordinary one-shot `run()` with `channelMode=split_channels` (0.126.0). A mid-stream child
  crash or timeout surfaces as the existing WS `{"type": "error", ...}` / close path instead
  of killing the API worker. Native crash isolation now covers every inference route.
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
- Vendor call queues (Netgsm) are **not** integrated as a database source. A folder source
  pointed at the recorder's export directory plus the import screen already covers the
  ingestion and call-queue use cases; a dedicated Netgsm source and its API/protocol contract
  are deliberately out of scope until a concrete integration requirement appears.
- A raw **file-vs-file** comparison mode is **not** offered. `identify` (search a file against
  the catalog) and `verify` (compare a file against a claimed speaker) are the supported
  comparisons; comparing two arbitrary unenrolled recordings has no identity decision to
  return and is left out until a concrete workflow needs it.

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

## Refinement decisions (recorded, not planned)

- `js_strings()` ships the whole translation catalog (all keys, both languages) to every
  page while `app.js` reads roughly eighteen; trimming is a payload-size decision the
  owner has not asked for.
- `snrDb`, per-reference `displayName`, `speakerId`, `modelKey` in `serialize_reference`
  are unread in-repo but are public v1 JSON surface; removal is an API contract decision.
- Legacy redirect endpoints and asset redirects: documented transition compatibility
  (`docs/interface/api-and-ui.md`), kept.
- No dead CSS classes, dead JS selectors, or orphan templates were found at audit time.

Domain calibration, folder-benchmark data leakage, stereo-threshold measurement, a richer quality measure, window sampling, Hybrid ablation and SER frame-level fusion were not moved into the default
behaviour. For the detailed risk list and the recommended verification matrix: [docs/operations/benchmark-and-datasets.md](benchmark-and-datasets.md).
