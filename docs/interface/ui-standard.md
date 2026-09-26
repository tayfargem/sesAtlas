# UI standard — as built

Status: **this is the governing UI document.** It replaces the pre-implementation
recommendation that previously stood here. The operator/admin UI described here is
implemented and live; this file records the rules it must keep obeying, not a proposal.

Audience: **5–10 operators per company install, at most ~32.** Not a consumer product, not
multi-tenant. Every rule below follows from that number.

## 1. The stack (decided, implemented, non-negotiable)

| Layer | Choice | Notes |
|---|---|---|
| Backend | FastAPI | JSON API, HTML pages, SSE, WebSocket. |
| Templating | Jinja2 | Server-rendered HTML. View logic stays in Python. |
| Server-driven updates | HTMX 2.0.4 | Small partial swaps only. Progressive enhancement. |
| Local interactivity | Alpine.js 3.14.9 | Disclosure, mobile menu, small local state. Page-scoped. |
| Styling | Pico CSS 2 + `ui/static/app.css` | No build step, no utility framework. |
| Audio | native `<audio controls>` + wavesurfer.js 7.8.6 | wavesurfer is **optional enhancement**. |
| Charts | Chart.js 4.4.3 | Loaded lazily, guarded against non-finite values. |
| Real-time | SSE for job progress; HTMX polling as default | WebSocket only for true audio streaming. |
| Storage | local disk + SQLite | Single host. A Docker image is also shipped (§4). |
| Jobs | FastAPI `BackgroundTasks` + single-slot `JobManager` | Durable snapshots in `JobStore`. |
| Build step | **none** | No `npm`, no `node_modules`, no Vite/Webpack/esbuild, no `package.json`. |

All five browser libraries load from a CDN. Vendoring is an open resilience decision
(see §6), not current behaviour.

## 2. Hard rules

1. **Standard forms must work with JavaScript disabled.** Every action is a real
   `POST`/`GET` to a server route that renders a full page or a partial. HTMX only upgrades
   an already-working form.
2. **Every HTMX endpoint needs a native fallback.** If the request is made without HTMX it
   must still return usable HTML or a redirect.
3. **Never remove a native fallback.** Native audio, result tables and forms stay even when
   an enhancement loads. Optional libraries must fail silently, not break the page.
4. **No client-side application framework.** No React/Vue/Svelte, no SPA router, no global
   client store (Zustand/Redux/TanStack Query). If a page needs shared client state, it
   needs a design discussion first.
5. **No build pipeline, ever, for a decision this small.** 5–10 users do not produce an
   SSR/scaling problem.
6. **Server-rendered HTML stays the single source of truth.** Do not re-implement a partial
   in JavaScript; bind the enhancement to what the server already renders.
7. **Icons are inline SVG/CSS.** No icon package.
8. **Accessibility is part of "done"**: semantic landmarks, labelled fields, `role=alert`
   for errors, `role=status` for progress, visible focus, ≥44px touch targets, one-column
   layout on narrow screens.
9. **No secrets in the browser, and no auth theatre.** There is no browser session auth
   today (§4). The UI must not imply protection it does not have.
10. **UI text is Turkish; API fields, config keys, job states and code identifiers are
    English.** Do not translate the machine-facing surface.

## 3. Layering — engines vs. control layer

**Target, not current state.** The `sa_*` packages below do not exist yet; today everything
still lives in the single `speaker_recognition` package. This section records the boundary
the engine separation ([`docs/plans/engine-split.md`](../plans/engine-split.md)) will
introduce and the rule the UI must obey once it does. No boundary test enforces this yet.

The UI is a **client of the app layer**, never of engine internals:

```text
sa_core        audio I/O, VAD, diarization, shared types, exceptions, utils
   ▲   ▲   ▲
   │   │   └── sa_emotion        (injects VAD/diarization ABCs, never their factories)
   │   └────── sa_stt
   └────────── sa_speaker        embedding, search, enrollment, identification
                ▲
                │
             sa_app              api/ · ui/ · cli/ · benchmark/ · orchestration/ · config
                ▲
                │
        browser (this document's scope)
```

- `sa_app/ui` may use any engine **through app services**. It must not import engine
  internals, config models, or optional backends.
- Engines must never import `sa_app`, `fastapi`, `jinja2`, or any template/static asset.
- Optional heavy backends (torch, onnxruntime, sherpa, faster-whisper, funasr) are imported
  **inside** the backend constructor, never at module import time.
- A temporary `speaker_recognition` compatibility package re-exports the old paths during
  the migration. It is import-only: no factories, no logic, no new names. Nothing new may be
  added to it.
- These rules will be machine-checked by `tests/unit/test_architecture_boundaries.py` once the
  split lands, not by convention. Until then nothing enforces them.

## 4. What is deliberately absent

| Absent | Reality |
|---|---|
| Browser session auth / roles | Not implemented. JSON API keeps its bearer token. Acceptable on a trusted LAN; revisit before any install is shared beyond one company, and before a call-detail surface is added. |
| Redis / Celery / RQ | Explicitly rejected. Single-slot `JobManager` + `BackgroundTasks` is the intended design for this scale. A general queue is not on the roadmap. |
| Container image | `Dockerfile` + `config/application-docker.yaml` | Shipped and documented. Env relocation via `SPEAKER_DATA_DIR` / `SPEAKER_MODEL_DIR`. |
| Kubernetes / managed deploy | Not part of this project's scope. |
| ECharts, Bootstrap, Tailwind, Shadcn, component libraries | Rejected on merit. Chart.js and Pico are the choices. |
| S3 / MinIO | Not planned. Local disk is sufficient at this scale. |
| Vendored frontend assets | Open decision (§6). |

A previous revision of this file asserted session-cookie auth and a Redis/Celery path as the
"finalized stack". Neither exists and neither is planned; the table above is the accurate
position.

## 5. Known capability limits (do not design around these silently)

- **`/v1/stream` is hard-wired to 8 kHz, 2 channels, PCM16LE** and runs diarization with
  `channel_mode=split_channels`. A browser microphone is mono, so a browser page cannot
  meaningfully drive it — duplicating one channel into two makes diarization meaningless.
  The real feed is telephony. **Do not build a browser live-STT screen.** Drive the
  endpoint from a script or a two-channel test file.
- **Result payloads are currently dumped as raw JSON** in a `<details>` block
  (`partials/job_detail.html`). Rich rendering from those same payloads is planned and needs
  no backend change. *Since 0.51.0 the job result card also draws a speaker timeline
  directly from `speakers[].segments[]`; the raw JSON block remains as the fallback.*
- **SSE job stream has no browser client yet.** It exists (`GET /ui/jobs/{id}/events`) and
  emits full change-detected snapshots, terminating on terminal state.
- **The job slot is single.** A second concurrent job is rejected with an explicit busy
  error, not queued. Surface that clearly; do not build queueing to hide it.
- **Word-level timestamps do not exist.** `STTResult` carries segments only, so
  click-to-seek is per *segment*, not per word.

## 6. Open decisions

- **Air-gapped or not?** If installs must work offline, htmx and Alpine must be vendored
  too, not just wavesurfer/Chart/regions. This widens the vendoring step and must be
  answered before it starts.
- **Call-center surfaces** (call pool, NetGSM ingestion, live transcription UI, TTS lab)
  are gated on backend work and owner answers. They are not UI-only tasks and are tracked
  in the UI adoption plan, not here.
- **Sidebar navigation?** Current top navigation + mobile disclosure menu is complete and
  works without JS. Revisit only if destinations grow past ~6.

## 7. When a build step would be justified

Only with **drag-and-drop multi-step audio annotation**, **multi-track editing with many
interdependent client states**, or **multiple frontend developers** for whom the HTMX
approach stops scaling. Even then: keep FastAPI and all inference in Python, and require an
owner-approved plan plus a migration path for the no-JS guarantee before introducing a build
step.

## 8. Delivered scope and verification

Status: **complete for the approved presentation scope** (`0.50.0`, 2026-09-25).

The route inventory and per-screen behaviour are in [api-and-ui.md](api-and-ui.md). What is
delivered shares one contract with the API:

- Source registration and source-file analysis use the same workflow helpers as the `/v1/*`
  endpoints.
- `api.allowed_data_roots`, `DataSourceRegistry` and `JobStore` remain the source of truth;
  UI paths are resolved and validated again at execution time.
- Job results are JSON-safe and path-sanitized before durable persistence.
- Source paths are shown only for explicitly managed source records.

**Compatibility and retirement.** Legacy `?tab=` links and old page URLs remain safe 307
redirects. Retired CSS/JS URLs redirect to `/ui/assets/app.css` or `/ui/assets/app.js`. The
old Python-generated HTML/CSS/JavaScript modules and their string-level tests were removed in
`0.50.0`; the packaged templates and static assets are the only production UI presentation.

**Verification baseline.** Deterministic route, workflow, job, sanitizer and retirement
tests; the existing API/integration suite; Playwright coverage of the source → registration →
analysis path and responsive layout; Ruff and mypy; and wheel inspection confirming the
packaged assets are present and the retired Python presentation modules are absent.

**Explicitly outside the UI scope.** These are separate follow-up work, not unfinished
presentation items: benchmark execution controls (the UI manages history and detail only),
browser session-cookie authentication and role enforcement (the existing bearer API behaviour
is unchanged), TTS implementation, and broader API/service decomposition.

## 9. Related documents

- `docs/interface/api-and-ui.md` — actual routes, jobs, security behaviour, compatibility.
- `docs/architecture/architecture.md` — package map and why the modules are separated.
- §8 of this document — delivered scope, verification baseline and explicit non-goals.
- `docs/operations/known-limitations.md` — current open technical debt.
- `docs/plans/ui-adoption.md` — planned result visualisation and queue work (Phase A/B), with
  Phase D gated.
- `docs/plans/engine-split.md` — engine/app separation this document's §3 describes.
