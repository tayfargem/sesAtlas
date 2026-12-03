# UI standard — as built

Status verified: 0.130.3 working tree (2026-12-03)

**Status:** this is the governing UI document. The operator/admin UI described here is implemented and live; this file records the rules it must keep obeying, not a proposal.

**Audience:** 5–10 operators per company install, at most ~32. Not a consumer product, not multi-tenant. Every rule below follows from that number.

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
| Jobs | FastAPI `BackgroundTasks` + multi-slot `JobManager` (bounded catalog-writer + one-shot job slots) | Durable snapshots in `JobStore`. |
| Build step | **none** | No `npm`, no `node_modules`, no Vite/Webpack/esbuild, no `package.json`. |

All five browser libraries load from a CDN. Vendoring is an open resilience decision (see §6), not current behaviour.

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
    of producing a field nobody can reach.

    **One page, two tiers, one vocabulary.** The whole schema is a single form at
    `/ui/admin/settings`, submitted once, so a promoted key and a grouped key can be changed in
    the same submission — a two-tab layout could not express that. The two tiers are curation
    over that one derivation, never a second copy of it:

    - `PINNED` is the short list of routinely-changed keys, promoted out of their section so it
      renders open at the top. It is excluded from the section groups, so no input renders
      twice, and a promoted key is **moved, never renamed** — the page shows one name per key.
      It is an explicit list rather than a derived one because "the settings that matter daily"
      would otherwise be a side effect of how the schema happens to be shaped (`search` alone is
      28 flat keys).
    - `NOT_EDITABLE` is the list of keys the form must not offer. They stay in the schema because
      shipped profiles and saved `.gui-local.json` files set them and `StrictModel` forbids
      unknown keys, so deleting them would stop those files loading rather than silence a dead
      option. Each entry states why the control would do nothing, and a test fails if one is
      added without a recorded reason. **The page lists the withheld keys explicitly**, because a
      section that silently vanishes (`logging`, whose every key is withheld) otherwise reads as
      an oversight rather than a decision.

    The remaining keys sit in native `<details>` disclosures grouped by top-level section, each
    showing how many settings it holds. The filter is a `GET` that re-renders a narrowed page
    rather than a client-side hide, so rule 6 holds and it works with scripting unavailable; it
    is a separate form from the settings form so filtering cannot discard an unsubmitted edit. A
    filtered submit changes only the keys on that page, including unticking a rendered checkbox.
    Validate reports how many keys *would* change, which sizes the edit before the rebuild that
    the apply notice warns about.

12. **`<button>` and `<a class="button">` render identically.** Pico styles `<button>` itself and
    does *not* style an anchor as a button, so the project styles the anchor in `a.button`. A
    rule written only for the anchor therefore leaves every real `<button>` on Pico's default:
    full-width and primary-coloured. That is how a toolbar of four actions rendered as four
    stacked bars, with "Sil" as a full-width red block beside a full-width blue "Geri al", and a
    `secondary` class that existed on nearly every submit button and did nothing. Both element
    names are styled in `ui/static/app.css`, and the destructive variant is declared at
    `button[type="submit"].button.danger` so it outranks the submit rule on specificity rather
    than on source order. `test_every_button_variant_is_styled_for_real_buttons_not_only_anchors`
    fails if a variant is added to one element name only.
13. **A long list is paged, indexed, or both — and the count says which.** Every catalog row
    carries a checkbox, links and an inline edit form, so rendering the whole list makes the page
    slow and unusable as the catalog grows. `/ui/catalog` sorts by `speakerId`, pages at
    `CATALOG_SPEAKERS_PER_PAGE`, and offers an A–Z index over that order; the heading reports the
    *filtered* count against the whole catalog (`5 / 59`) rather than the rows on screen, and a
    `page X of Y` caption accounts for the pager. Anything that makes a bulk action reach only
    the rendered rows must **say so in the label** (`· on this page`), because a bounded table
    otherwise reads as the whole catalog.

## 3. Layering — engines vs. control layer

**Current state.** The `sa_*` packages below exist and `sa_app` is the only control layer. The rules are enforced mechanically by `tests/unit/test_architecture_boundaries.py`, not by convention.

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
- These rules are machine-checked by `tests/unit/test_architecture_boundaries.py`;
  `tests/unit/test_engine_import_isolation.py` additionally proves each engine imports with
  the heavy backends blocked.

## 4. What is deliberately absent

| Absent | Reality |
|---|---|
| Browser session auth / roles | Not implemented. JSON API keeps its bearer token. Acceptable on a trusted LAN; revisit before any install is shared beyond one company, and before a call-detail surface is added. |
| Redis / Celery / RQ | Explicitly rejected. The in-process multi-slot `JobManager` + `BackgroundTasks` is the intended design for this scale. A general queue is not on the roadmap. |
| Kubernetes / managed deploy | Not part of this project's scope. |
| ECharts, Bootstrap, Tailwind, Shadcn, component libraries | Rejected on merit. Chart.js and Pico are the choices. |
| S3 / MinIO | Not planned. Local disk is sufficient at this scale. |
| Vendored frontend assets | Open decision (§6). |

A container image (`Dockerfile` + `config/application-docker.yaml`) is shipped and documented, with path relocation via `SPEAKER_DATA_DIR` / `SPEAKER_MODEL_DIR`.

## 4a. Localisation (delivered, `0.58.0`)

The operator interface ships in **Turkish (default) and English**. The contract is deliberately narrow, because rule 10 draws a line the UI must not cross.

**Translated — presentation only.** Navigation, page and section headings, form labels and their help text, buttons, table headers, status and empty-state copy, error and success notices, `aria-label`
/ `title` / `alt` text, duration units (`sn`/`dk`/`sa` versus `s`/`min`/`h`), and the strings `app.js` writes into the page (job strip, theme toggle, timeline labels, the path-picker status line).

**Not translated — machine-facing surface.** API route paths, request and response field names, configuration keys and their values (`folder`, `database`, `numpy`, `faiss`, `cosine`, `l2`, `hamming`,
`hybrid`, `subprocess`, `inline`), job `kind` and `state` values, speaker types (`HUMAN`, `ROBOT`), CSV headers, and every identifier in code. These are read by scripts, logs and API clients;
translating them would break those readers. Operator-supplied *data* — source display names, file paths, speaker display names — is likewise shown as entered, never machine-translated.

**Mechanism, and why it is server-side.** The catalogue lives in `src/sa_app/ui/i18n.py` as `CATALOG: {key: {"tr": …, "en": …}}`. Turkish is the source language: lookup falls back to `tr`, then to the
key, so a missing entry degrades to readable Turkish rather than a raw key or an exception. Templates call `t('key')`; the router uses `translate(key, locale)` for the notices and errors it builds
itself.

Translation happens on the server rather than by swapping strings in the browser, for three reasons: rule 6 makes the server-rendered HTML the single source of truth; a client-side swap would leave
the page half-translated wherever JavaScript is absent; and it would need a shared client store, which rule 4 forbids. The progressive enhancements in `app.js` read the resolved catalogue from a
`<script type="application/json" id="ui-strings">` blob that both the shell and the HTMX-swapped job partial inject, with a small Turkish fallback map so a missing blob cannot surface a raw key.

**Switching.** The switch in the left panel is two plain links to `GET /ui/lang/{locale}?next=…`. It sets the `sesatlas-lang` cookie (one year, `SameSite=Lax`) and 303-redirects back to the page the
operator came from, so it works with JavaScript disabled (rules 1 and 2) and survives a reload without any client state. `next` is validated as a same-origin absolute path; an external or
protocol-relative target is discarded in favour of `/ui/workspace`. The link embeds the current page's address percent-encoded, because a raw query string would otherwise have every parameter after
the first `&` parsed as a sibling of the switch's own query and lost on the redirect; a page opened through a filtered link such as `?operation=verify&source=…` therefore returns to exactly that
state. With no cookie the locale falls back to the first supported tag in `Accept-Language`, then to Turkish.

**Keeping it honest.** `tests/unit/test_ui_i18n.py` walks the templates and `app.js` and fails if either references a key absent from the catalogue, if any key lacks a `tr` or `en` value, if an
English entry still contains Turkish characters, and if the route would redirect off-site. A Playwright test switches the language and checks the shell, a second page and the persisted choice.

## 5. Known capability limits (do not design around these silently)

- **`/v1/stream` is hard-wired to 8 kHz, 2 channels, PCM16LE** and runs diarization with
  `channel_mode=split_channels`. A browser microphone is mono, so a browser page cannot
  meaningfully drive it — duplicating one channel into two makes diarization meaningless.
  The real feed is telephony. **Do not build a browser live-STT screen.** Drive the
  endpoint from a script or a two-channel test file. This is why the left panel has no
  "Record" entry: a browser mic cannot satisfy the channel contract the endpoint requires, so
  such a screen would render results it cannot produce. Supporting a mono browser capture is
  a backend change to the stream handler, not a UI task, and is not in scope.
- **Writer and one-shot slots are bounded.** A catalog writer beyond `api.max_writer_jobs` is
  rejected with an explicit busy error, and a one-shot job beyond `api.max_concurrent_jobs` with an
  explicit limit error; neither is queued. Surface both facts clearly; do not build queueing to hide them. The job model contract lives in [api-and-ui.md](api-and-ui.md#persistent-background-jobs).
- **Word-level timestamps do not exist.** `STTResult` carries segments only, so
  click-to-seek is per *segment*, not per word.

## 6. Open decisions

- **Air-gapped or not?** If installs must work offline, the libraries must be vendored. Today
  **none** of them are — all five (Pico, HTMX, Alpine, wavesurfer, Chart.js) load from a CDN —
  so a vendoring step must include htmx and Alpine as well, not just the optional
  wavesurfer/Chart enhancements. This widens the vendoring step and must be
  answered before it starts.
- **Call-center surfaces** (call pool, NetGSM ingestion, live transcription UI, a richer TTS lab)
  are gated on backend work and owner answers. They are not UI-only tasks and are tracked
  in [../plans/TODO.md](../plans/TODO.md), not here. (The core text-to-speech screen shipped as
  `/ui/tts` and is documented in [api-and-ui.md](api-and-ui.md).)

**Decided since:** primary navigation is a fixed left panel (`0.63.0`); since `0.69.0` it is the shell's only chrome, carrying the brand, the live job/readiness status, the language switch and the
theme toggle. It is built from the `_NAV_ITEMS` inventory in `api/routers/ui.py` (a test fails if an entry points at a missing route), pairs an inline SVG with a visible label, marks the active entry
with `aria-current`, keeps a 44px tap target, and collapses to a horizontal strip below 900px. The two operation entries (Speech to text, Emotion) deep-link into the analysis form with `?operation=`
preselected and mark *themselves* current.

## 7. When a build step would be justified

Only with **drag-and-drop multi-step audio annotation**, **multi-track editing with many interdependent client states**, or **multiple frontend developers** for whom the HTMX approach stops scaling.
Even then: keep FastAPI and all inference in Python, and require an owner-approved plan plus a migration path for the no-JS guarantee before introducing a build step.

## 8. Delivered scope and verification

Status: **complete for the approved presentation scope** (`0.50.0`, 2026-09-25).

The route inventory and per-screen behaviour are in [api-and-ui.md](api-and-ui.md). What is delivered shares one contract with the API:

- Source registration and source-file analysis use the same workflow helpers as the `/v1/*`
  endpoints.
- `api.allowed_data_roots`, `DataSourceRegistry` and `JobStore` remain the source of truth;
  UI paths are resolved and validated again at execution time.
- Job results are JSON-safe and path-sanitized before durable persistence.
- Source paths are shown only for explicitly managed source records.
- The settings screen is one page over the whole configuration schema: a promoted tier of
  routinely-changed keys, then every remaining key grouped into section disclosures, narrowed
  by a server-rendered key filter, with Validate / Apply / Save in a sticky action bar and
  Validate reporting how many keys would change (rule 11).
- Legacy `?tab=` links and old page URLs remain safe 307 redirects. Retired CSS/JS URLs
  redirect to `/ui/assets/app.css` or `/ui/assets/app.js`; the old Python-generated HTML/CSS/
  JavaScript modules and their string-level tests were removed in `0.50.0`. The retired
  `/ui/admin/settings/advanced` tab is a 307 redirect to `/ui/admin/settings`.

**Verification baseline.** Deterministic route, workflow, job, sanitizer and retirement tests; the existing API/integration suite; Playwright coverage of the source → registration → analysis path and
responsive layout; Ruff and mypy; and wheel inspection confirming the packaged assets are present and the retired Python presentation modules are absent.

**Explicitly outside the UI scope.** These are separate follow-up work, not unfinished presentation items: benchmark execution controls beyond history, detail and re-running a stored configuration
(the UI manages those three only), browser session-cookie authentication and role enforcement (the existing bearer API behaviour is unchanged; the UI itself is exempt from the bearer token and relies
on the network boundary), and broader API/service decomposition.

## 9. Related documents

- `docs/interface/api-and-ui.md` — actual routes, jobs, security behaviour, compatibility.
- `docs/architecture/architecture.md` — package map and why the modules are separated.
- §4a of this document — the localisation contract: what is translated, what is not, and why
  it is server-side.
- `docs/operations/known-limitations.md` — current open technical debt.
- `docs/plans/TODO.md` — the decision-gated UI surfaces and the remaining structural work.
