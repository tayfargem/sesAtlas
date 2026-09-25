# SesAtlas operator/admin UI migration plan

## Decision

Replace the current Python-generated HTML/CSS/JavaScript presentation with a
server-rendered FastAPI UI. Keep the existing `/v1/*` JSON contracts and domain
services as the source of truth while the browser UI is migrated incrementally.

The target stack is FastAPI, Jinja2, Pico CSS, HTMX, Alpine.js, wavesurfer.js,
Chart.js, SSE, SQLite, and local file storage. There is no Node.js or frontend
build pipeline.

Session-cookie authentication is deliberately deferred to a later step. The
first implementation keeps the current bearer-token behavior for the JSON API
and does not add a second authentication system yet.

## Product scope

Primary operator flow:

1. Sources
2. Speaker registration
3. Analysis

Secondary operator areas:

- Jobs and durable progress
- Speaker catalog
- Integrity/coherence

Admin areas implemented in this phase:

- Settings
- Benchmark history/detail management
- System status

Benchmark execution controls remain outside this presentation migration until
their service-level execution and authorization contract is resolved. The
legacy architecture/dashboard/settings pages and inline presentation assets
were retired in 0.50.0; their URLs remain compatibility redirects. Existing API
endpoints are not removed as part of the presentation migration.

## Target routes

```text
/ui/workspace
/ui/sources
/ui/enroll
/ui/analyze
/ui/jobs
/ui/catalog
/ui/admin/settings
/ui/admin/benchmarks
/ui/admin/benchmarks/{id}
/ui/admin/system
```

Major navigation uses ordinary server-rendered page requests. HTMX is reserved
for source inventory, job updates, filtering, and other small partial updates.
Alpine is limited to local disclosure, dialog, and mobile-navigation state.

Selected source context is carried in the URL, for example:

```text
/ui/enroll?source=<source-id>
/ui/analyze?source=<source-id>
```

The existing `?tab=` links remain compatibility redirects during the migration.

## Implemented workflow behavior

- `/ui/sources` shares `DataSourceRegistry` and `api.allowed_data_roots` with
  `/v1/data-sources`; add, toggle, delete, inventory, and server-side folder
  browsing have ordinary form/anchor fallbacks and HTMX partial responses.
  Folder and SQLite browser entries can populate the source form when JavaScript
  is available; the path remains directly editable without JavaScript. HTMX
  validation failures are swapped into the source list with the native form
  response retained as the fallback.
- `/ui/enroll` and `/ui/analyze` use the same source-enrollment and source-file
  analysis helpers as the JSON endpoints. Source-relative paths are resolved
  again at execution time, and UI results are sanitized before entering a
  durable job snapshot.
- UI enrollment and analysis submissions reserve the existing single
  `JobManager` slot through FastAPI `BackgroundTasks`. Progress, pause/resume/
  stop controls, terminal errors, and JSON-safe result snapshots are stored by
  `JobStore`; no RQ, Celery, Redis, or second queue has been added.
- `/ui/jobs` uses one-second HTMX updates while a job is running and exposes
  `/ui/jobs/{job_id}/events` as an SSE alternative. Terminal states stop
  polling. CSV export is available when a result contains tabular data.
- wavesurfer.js and Chart.js load from pinned CDN URLs only as enhancements;
  native audio controls and result tables remain available when a CDN or the
  browser cannot load them.

## Implementation phases

### Phase 1: presentation foundation and sources

- Add Jinja2 as a runtime dependency.
- Add packaged templates and static CSS/JavaScript under `speaker_recognition.ui`.
- Replace the root/workspace presentation with a small responsive shell.
- Implement source listing, add, enable/disable, delete, and inventory partials.
- Reuse the existing `DataSourceRegistry` and allowed-root validation.
- Keep old specialist pages available until their replacements are implemented.

### Phase 2: registration and jobs

- Add source-first registration pages for single, batch, and multi-speaker modes.
- Move long-running UI work behind a durable job submission boundary.
- Reuse `JobManager`/`JobStore` and expose progress, pause, resume, and stop.
- Keep synchronous `/v1/*` behavior compatible while the UI runner is introduced.

### Phase 3: analysis and media

- Add identify, verify, process, emotion, and transcription pages.
- Use wavesurfer.js with a native audio fallback.
- Load Chart.js only when a result contains chartable data.
- Add CSV export and accessible result tables.

### Phase 4: catalog, integrity, and admin

- Move catalog and integrity tools to secondary pages.
- Move settings, benchmarks, and system status under `/ui/admin`.
- Replace the architecture diagram with a compact status view.

### Phase 5: retirement and documentation

Status: completed in 0.50.0. Legacy URLs remain as redirects for compatibility;
production no longer imports or serves the retired inline presentation modules.

- Remove old inline UI modules and asset routes after replacement coverage passes.
- Replace string-level tests tied to old DOM IDs and inline scripts.
- Keep documented redirects for legacy URLs for at least one release.
- Update API/UI, architecture, and operator documentation.

## Technical constraints

- Use `pathlib.Path`, typed public functions, and server-side validation.
- Do not duplicate source-path safety or domain validation in templates/routes.
- Do not import optional model backends at module import time.
- Do not expose arbitrary filesystem paths in job results or unrelated pages;
  show a source path only as part of an explicitly managed source record.
- Standard form submissions must work without JavaScript.
- HTMX responses must have a full-page fallback and useful error states.
- Use one heavy-job slot initially; document the single-worker limitation.
- Do not add a durable queue until blocking or restart-recovery measurements justify it.

## Accessibility and tablet requirements

The new UI must provide semantic landmarks, labels, fieldsets, keyboard focus,
visible focus indicators, live status regions, non-color-only status, 44px touch
targets, reduced-motion support, and no horizontal page overflow. Major pages
must collapse to one column on narrow tablets. Charts require textual/table
fallbacks and audio requires native controls when wavesurfer is unavailable.

## Verification

Each phase must pass:

- Deterministic unit tests for routes, view models, validation, and compatibility redirects.
- Existing `/v1/*` API tests.
- Ruff and mypy.
- Browser smoke coverage at phone, tablet, and desktop widths.
- A source-to-registration-to-analysis path with fake services.
- Job progress and terminal-state checks.
- Packaging verification that templates and static files are included in the wheel.

## Current implementation status

Phases 1–5 are implemented for the replacement operator/admin surface:

- path-based Jinja shell and responsive CSS/JavaScript;
- source inventory and server-side allowed-root folder/SQLite browsing;
- shared source enrollment and source-file analysis workflows;
- durable UI jobs with terminal-state snapshots, controls, HTMX updates, SSE,
  and CSV export;
- analysis media/chart enhancements with native/table fallbacks;
- catalog, integrity, settings, benchmark history/detail, and system status;
- compatibility redirects and packaged templates/static assets;
- retirement of the old Python-generated pages and inline asset modules.

Benchmark execution controls, browser session-cookie authentication, and role
enforcement remain deferred by design; the existing bearer API behavior is
unchanged. Remaining UI work is limited to defects found in the replacement
workflow and any separately approved service-contract work.
