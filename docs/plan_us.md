# SesAtlas operator/admin UI status

Status: **complete for the approved presentation scope** (`0.50.0`, 2026-09-25).

## Delivered surface

The browser presentation is server-rendered with FastAPI and packaged Jinja
assets. The primary operator path is:

1. `/ui/sources`
2. `/ui/enroll?source=<source-id>`
3. `/ui/analyze?source=<source-id>`

Secondary and administration routes are:

- `/ui/workspace`
- `/ui/jobs`
- `/ui/catalog`
- `/ui/admin/settings`
- `/ui/admin/benchmarks`
- `/ui/admin/benchmarks/{id}`
- `/ui/admin/system`

Major navigation uses ordinary page requests. HTMX is limited to small partial
updates; Alpine is reserved for local disclosure and mobile navigation. The
stack uses Pico CSS, HTMX `2.0.4`, Alpine.js `3.14.9`, wavesurfer.js `7.8.6`,
Chart.js `4.4.3`, native Web Audio/browser fallbacks, and no Node.js or frontend
build pipeline.

## Shared behavior

- Source registration and source-file analysis use the same workflow helpers as
  the `/v1/*` endpoints.
- `api.allowed_data_roots`, `DataSourceRegistry`, and `JobStore` remain the source
  of truth; UI paths are resolved and validated again at execution time.
- UI jobs use the single `JobManager` slot with FastAPI `BackgroundTasks`; no
  external queue or second worker system was added.
- Job results are JSON-safe and path-sanitized before durable persistence.
- Progress, terminal states, pause/resume/stop, HTMX updates, SSE, and CSV
  export are available where the underlying operation supports them.
- Native audio, result tables, and standard form submissions remain available
  when optional JavaScript or CDN enhancements fail.
- Source paths are shown only for explicitly managed source records.

## Compatibility and retirement

Legacy `?tab=` links and old page URLs remain safe 307 redirects. Retired CSS/JS
URLs redirect to `/ui/assets/app.css` or `/ui/assets/app.js`. The old
Python-generated HTML/CSS/JavaScript modules and their string-level tests were
removed in `0.50.0`; the packaged templates and static assets are now the only
production UI presentation.

## Verification baseline

The completed UI is covered by:

- deterministic route, workflow, job, sanitizer, and retirement tests;
- existing API/integration tests;
- Playwright source → registration → analysis and responsive layout coverage;
- Ruff and mypy;
- wheel inspection confirming packaged templates/static assets and no retired
  Python presentation modules.

## Explicitly outside this UI scope

The following remain separate follow-up work and are not unfinished presentation
items:

- benchmark execution controls (the UI manages history/detail only);
- browser session-cookie authentication and role enforcement (existing bearer
  API behavior is unchanged);
- TTS implementation and its optional runtime;
- broader API/service decomposition and deployment concerns.
