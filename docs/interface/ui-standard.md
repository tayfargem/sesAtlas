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
10. **UI text is localised, Turkish by default; API fields, config keys, job states and code
    identifiers are English.** Do not translate the machine-facing surface. Localisation is
    presentation-only and server-rendered — see §4a.
11. **A screen that edits configuration derives its fields from `ApplicationConfig`, not from a
    hand-written list.** `ui/advanced_settings.py` walks the schema, so a new key is editable in
    the UI the moment it is declared and a key cannot go missing; field labels are the dotted
    configuration keys, which keeps rule 10 intact without a translated alias layer. A new
    annotation the walker cannot map raises `TypeError` on purpose, so it fails a test instead
    of producing a field nobody can reach. A key that is real but not a decision an operator
    makes — `app.mode` is the only one today — is withheld through the module's `NOT_EDITABLE`
    set rather than deleted from the schema, because a shipped profile or saved
    `.gui-local.json` that still sets it must keep loading. Each entry states why the control
    would do nothing, and a test fails if one is added without that reason.

## 3. Layering — engines vs. control layer

**Current state.** The `sa_*` packages below exist and `sa_app` is the only control layer. The
rules are enforced mechanically by `tests/unit/test_architecture_boundaries.py`, not by
convention.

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
- The `speaker_recognition` compatibility package that re-exported the pre-split paths
  during the migration has been deleted. `tests/unit/test_architecture_boundaries.py` fails
  if the directory reappears, if any engine imports it, or if an undeclared top-level
  package is added.
- These rules are machine-checked by `tests/unit/test_architecture_boundaries.py`;
  `tests/unit/test_engine_import_isolation.py` additionally proves each engine imports with
  the heavy backends blocked.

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

## 4a. Localisation (delivered, `0.58.0`)

The operator interface ships in **Turkish (default) and English**. The contract is
deliberately narrow, because rule 10 draws a line the UI must not cross.

**Translated — presentation only.** Navigation, page and section headings, form labels and
their help text, buttons, table headers, status and empty-state copy, error and success
notices, `aria-label` / `title` / `alt` text, duration units (`sn`/`dk`/`sa` versus
`s`/`min`/`h`), and the strings `app.js` writes into the page (job strip, theme toggle,
timeline labels, the path-picker status line).

**Not translated — machine-facing surface.** API route paths, request and response field
names, configuration keys and their values (`folder`, `database`, `numpy`, `faiss`,
`cosine`, `l2`, `hamming`, `hybrid`, `subprocess`, `inline`), job `kind` and `state` values,
speaker types (`HUMAN`, `ROBOT`), CSV headers, and every identifier in code. These are read
by scripts, logs and API clients; translating them would break those readers. Operator-supplied
*data* — source display names, file paths, speaker display names — is likewise shown as
entered, never machine-translated.

**Mechanism, and why it is server-side.** The catalogue lives in
`src/sa_app/ui/i18n.py` as `CATALOG: {key: {"tr": …, "en": …}}`. Turkish is the
source language: lookup falls back to `tr`, then to the key, so a missing entry degrades to
readable Turkish rather than a raw key or an exception. Templates call `t('key')`; the router
uses `translate(key, locale)` for the notices and errors it builds itself.

Translation happens on the server rather than by swapping strings in the browser, for three
reasons: rule 6 makes the server-rendered HTML the single source of truth; a client-side swap
would leave the page half-translated wherever JavaScript is absent; and it would need a shared
client store, which rule 4 forbids. The progressive enhancements in `app.js` read the
resolved catalogue from a `<script type="application/json" id="ui-strings">` blob that both
the shell and the HTMX-swapped job partial inject, with a small Turkish fallback map so a
missing blob cannot surface a raw key.

**Switching.** The switch in the left panel is two plain links to `GET /ui/lang/{locale}?next=…`.
It sets the `sesatlas-lang` cookie (one year, `SameSite=Lax`) and 303-redirects back to the
page the operator came from, so it works with JavaScript disabled (rules 1 and 2) and survives
a reload without any client state. `next` is validated as a same-origin absolute path; an
external or protocol-relative target is discarded in favour of `/ui/workspace`. The link embeds
the current page's address percent-encoded, because a raw query string would otherwise have every
parameter after the first `&` parsed as a sibling of the switch's own query and lost on the
redirect; a page opened through a filtered link such as `?operation=verify&source=…` therefore
returns to exactly that state. With no cookie the locale falls back to the first supported tag in
`Accept-Language`, then to Turkish.

**Keeping it honest.** `tests/unit/test_ui_i18n.py` walks the templates and `app.js` and fails
if either references a key absent from the catalogue, if any key lacks a `tr` or `en` value,
if an English entry still contains Turkish characters, and if the route would redirect
off-site. A Playwright test switches the language and checks the shell, a second page and the
persisted choice.

## 5. Known capability limits (do not design around these silently)

- **`/v1/stream` is hard-wired to 8 kHz, 2 channels, PCM16LE** and runs diarization with
  `channel_mode=split_channels`. A browser microphone is mono, so a browser page cannot
  meaningfully drive it — duplicating one channel into two makes diarization meaningless.
  The real feed is telephony. **Do not build a browser live-STT screen.** Drive the
  endpoint from a script or a two-channel test file. This is why the left panel has no
  "Record" entry: a browser mic cannot satisfy the channel contract the endpoint requires, so
  such a screen would render results it cannot produce. Supporting a mono browser capture is
  a backend change to the stream handler, not a UI task, and is not in scope.
- **The job slot is single.** A second concurrent job is rejected with an explicit busy
  error, not queued. Surface that clearly; do not build queueing to hide it.
- **Word-level timestamps do not exist.** `STTResult` carries segments only, so
  click-to-seek is per *segment*, not per word.

## 6. Open decisions

- **Air-gapped or not?** If installs must work offline, the libraries must be vendored. Today
  **none** of them are — all five (Pico, HTMX, Alpine, wavesurfer, Chart.js) load from a CDN —
  so a vendoring step must include htmx and Alpine as well, not just the optional
  wavesurfer/Chart enhancements. This widens the vendoring step and must be
  answered before it starts.
- **Call-center surfaces** (call pool, NetGSM ingestion, live transcription UI, TTS lab)
  are gated on backend work and owner answers. They are not UI-only tasks and are tracked
  in [../plans/TODO.md](../plans/TODO.md) and [../plans/tts.md](../plans/tts.md), not here.
- **Sidebar navigation — decided, shipped in `0.63.0`.** The condition this entry used to
  set ("revisit a sidebar only if destinations grow well past this set") has been met: the
  panel carries ten entries, because Speech to text and Emotion are destinations in their
  own right. The 0.61.0 top bar was replaced by a fixed-width left panel, and as of `0.69.0`
  the panel is the shell's only chrome: the brand, the live job/readiness status, the language
  switch and the theme toggle moved into it and the top bar is gone. The shell is a two-column
  CSS grid and collapses to
  one column below 900px, where the panel lies flat above the page with the destinations as a
  horizontally scrollable strip. The inventory lives in
  `_NAV_ITEMS` in `api/routers/ui.py` rather than in the template, so an entry pointing at a
  route that no longer exists fails `tests/unit/test_ui_shell.py` instead of 404-ing an
  operator. The two operation entries deep-link into the analysis form with `?operation=`
  preselected and mark *themselves* current, because the operator asked for a function
  rather than for the screen that happens to host it.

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
- The shell ships in Turkish (default) and English, presentation-only, switched by a
  cookie-backed link that works without JavaScript (§4a).
- The workspace header reports source readiness and catalog coverage beside the primary
  action, and a grid card links to the newest completed result so an operator can resume
  without opening Jobs.
- The running job card is driven by the SSE stream (`GET /ui/jobs/{id}/events`) as a
  notification channel: on a terminal state the client asks the server to re-render the
  same HTMX partial, and if the stream cannot open or drops, a 1 s HTMX poll is restored.
  The result card renders the payload richly — waveform, speaker timeline, identity
  gauge, match table, score chart, emotion timeline and click-to-seek transcript — with
  the raw JSON `<details>` kept as the no-JavaScript fallback.
- The shell is denser and web-first: Pico's viewport-scaled root font is pinned to 100%,
  `.sr-only` is defined so captions and column headers stay hidden, and a Jobs row action is
  a bordered control that links to the `#job-panel` fragment so selecting a job is visibly
  acknowledged.
- Since `0.63.0` the primary navigation is a left panel rather than a top bar (§6), and since
  `0.69.0` that panel is the shell's only chrome: it carries the brand, the live
  job/readiness status, the language switch and the theme toggle as well as every destination,
  and there is no top bar. It is
  built from one router-side inventory, pairs an inline SVG with a visible label on every
  entry, marks the active entry with `aria-current`, keeps a 44px tap target, and becomes a
  horizontal strip below 900px. Speech to text and Emotion are reachable as panel entries
  that preselect the matching analysis operation.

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
- §4a of this document — the localisation contract: what is translated, what is not, and why
  it is server-side.
- §8 of this document — delivered scope, verification baseline and explicit non-goals.
- `docs/operations/known-limitations.md` — current open technical debt.
- `docs/plans/TODO.md` — the decision-gated UI surfaces and the remaining structural work.
