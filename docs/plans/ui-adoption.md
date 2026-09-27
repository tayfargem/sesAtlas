# Plan — adopt `revizeUI.md` features without a frontend rewrite

Target repo: `/home/tyf/spid/sesAtlas`
Baseline at plan time: `0.50.2` (commit `43a8948`), working tree clean.
Status: **in progress.** Phases A, B and C are delivered; Phase D is blocked on
owner decisions.

**Paths:** this plan was written against the pre-split layout, where everything lived under
`src/speaker_recognition/`. The engine split has since moved it, so the module references
below are recorded as the post-split paths (`sa_app/`, `sa_speaker/`, `sa_stt/`,
`sa_emotion/`), and line numbers are dropped because they no longer hold. The `ui/`,
`api/`, `static/` and `templates/` trees named here are now `sa_app/ui/`, `sa_app/api/`
and so on; no asset or route was renamed.

**Owner decisions applied to this plan:**

- **Order:** this UI plan ran **before** the engine split, so the split's `git mv` carried
  the committed UI work along. That ordering is now history, not a constraint.
- **Connectivity:** installs **have internet**. Offline vendoring is dropped; CDN loading
  stays as-is and no air-gap question gates this work.
- **Versioning and commit types are not planned here.** They are decided when each stage is
  finished, and the bump is taken at that point.
- **This plan is a working file** and is not indexed in `docs/README.md`.

---

## 1. Decision record

**Audience (owner-confirmed):** the production system is installed per company, serving
**5–10 operators, at most 32**. It is not a multi-tenant, high-scale product.

Therefore:

| `revizeUI.md` section | Disposition | Reason |
|---|---|---|
| §1 library table (React, Vite, TypeScript, Tailwind, Shadcn, Zustand, Recharts, Lucide) | **Rejected** | No frontend-scale problem exists at 5–10 users. A build pipeline is pure cost. |
| §3 Faz 1 (Vite scaffold, Shadcn, Tailwind) | **Rejected** | Same. |
| §2 screen/flow intent (speaker timeline, transcript, emotion, identity gauge, live view) | **Adopted** | Describes real product value; implementable on the current stack. |
| §3 Faz 2–4 (wavesurfer regions, backend integration, TTS lab) | **Adopted in part** | Wavesurfer regions yes. TTS and call-queue need backend work first — see Phase D. |

`docs/interface/ui-standard.md` **remains the governing document** and needs no change. `revizeUI.md` is
kept in-tree as the feature source; §1/§3-Faz-1 are rejected by this plan. Consider adding a
one-line note at the top of `revizeUI.md` recording that decision so the next reader is not
misled (Phase 0, step 0.4).

**The stack stays:** FastAPI + Jinja2 + HTMX 2.0.4 + Alpine 3.14.9 + Pico CSS 2 +
wavesurfer.js 7.8.6 + Chart.js 4.4.3 + SSE. No Node, no build step, no bundler.

### Explicit non-goals (must not appear in any commit)

Node / npm / `node_modules` / lockfile · Vite / Webpack / esbuild · TypeScript · React / Vue /
Svelte / SPA router · Zustand / Redux / TanStack Query · Tailwind / Shadcn · Redis / Celery ·
Postgres · Docker / Kubernetes · SSO / OAuth / multi-tenancy · component library ·
`package.json`.

Also rejected on merit, not just stack: Zustand to track "currently playing second" (a single
wavesurfer instance already owns that state); Recharts/ApexCharts (Chart.js is already
integrated and bound to the result payload); "Lucide React" cited for live STT streaming (an
icon library, not a streaming requirement).

---

## 2. Enabling facts, verified at `0.50.2`

This section is a **snapshot taken when the plan was written**, not a description of the
current tree. It is kept because it is the justification for the prioritisation below, and
because the payload keys it lists are still the contract. Do not re-derive it; do not
assume the old Python-generated UI (retired in `0.50.0`) still exists.

**The backend already produces everything the analysis screen needs.** At `0.50.2` it was
dumped into a raw `<pre>` in `templates/partials/job_detail.html`; Phase A replaced that with
the real visualisation and left the `<pre>` as the no-JavaScript fallback.

| Needed for | Payload key | Source |
|---|---|---|
| Per-speaker timeline regions | `speakers[].segments[].{startSeconds,endSeconds}` | `SpeakerResult.segments` populated at `sa_speaker/identification.py`; camelCased by `sa_app/api/serializers.py` |
| Speaker-labelled regions (dedicated op) | `segments[].{speakerLabel,startSeconds,endSeconds}` | `sa_app/api/inference_worker.py` |
| Transcript with click-to-seek | `transcript.segments[].{startSeconds,endSeconds,text,confidence}` | `sa_stt/base.py`, `sa_app/api/serializers.py` |
| Emotion/sentiment timeline | `tracks[].windows[].{startSeconds,endSeconds,summary.dominantSentiment}` (standalone op) or `emotion.*` (embedded in `process`) | `sa_emotion/types.py`, `sa_app/api/inference_worker.py` |
| Identity gauge | `speakers[].{identity,similarity,decision}` | already partially charted |
| Domain model contract | `DiarizedSegment`, `SpeakerResult`, `EmotionTrackResult`, `TranscriptSegment` | `sa_core/types.py`, `sa_speaker/types.py`, `sa_emotion/types.py`, `sa_stt/base.py` |

**Infrastructure that exists but is unused by the browser:**

- SSE job stream: `GET /ui/jobs/{job_id}/events` — `sa_app/api/routers/ui.py`. Emits the
  **full job snapshot JSON**, change-detected, 1 s, terminates on terminal state. No client.
- Live STT WebSocket: `GET /v1/stream` — `sa_app/api/app.py`. Live STT + emotion windows.
  No client. **Hard-wired to 8 kHz, 2 channels, PCM16LE** (`sa_app/streaming/live_stream.py`) —
  see the caveat in §7.
- Vendored frontend assets: **none**. All five libraries load from jsdelivr —
  `sa_app/ui/templates/base.html`, `sa_app/ui/static/app.js`.

**Constraint that shapes prioritisation:** `JobManager` is a **single-slot** job store
(`docs/operations/known-limitations.md:38`). With 5–10 operators this — not the frontend — is the real
contention point, which is why Phase B is about queue visibility.

**Wavesurfer regions plugin is a clean drop-in:** `wavesurfer.js@7.8.6/dist/plugins/regions.min.js`
is a **UMD** build (11,953 bytes) exposing `window.RegionsPlugin`, the same shape as the
`dist/wavesurfer.min.js` the app already loads. It can be added to the existing lazy
script-tag loader in `sa_app/ui/static/app.js`. There is no ESM/UMD interop problem.

---

## 3. Execution rules (per repo `AGENTS.md`)

- One step per commit. Message format `{type}(sesatlas {version}): {summary}` + body, via
  `scripts/bump_version.py bump`.
- `feat` → minor bump, `fix`/`test`/`docs`/`maint` → patch. Version increments once per commit.
- Quality gate before every commit: `.venv/bin/python -m pytest tests/unit`,
  `-m ruff check .`, `-m mypy`. Playwright steps additionally run
  `tests/integration/test_ui_smoke.py`.
- Preserve unrelated working-tree changes; never fold them into a commit.
- Update docs when behaviour or layout changes.

---

## 4. Phase 0 — dropped

Offline vendoring is **removed**: the owner confirmed installs have internet, so the
CDN-loaded libraries in `templates/base.html:8-12` and `static/app.js:5-8` stay as they are and
no air-gap question gates this work. `docs/interface/ui-standard.md` §6 already records vendoring as an open
resilience decision rather than current behaviour; nothing here changes that.

One documentation step survives, because it is not about connectivity:

- [x] **0.1 Record the `revizeUI.md` disposition** — a short header note on the root-level
  `revizeUI.md` stating that its §1 library table and §3 Faz 1 are rejected and that
  `docs/interface/ui-standard.md` is the governing standard, pointing here for the adopted features.
  Without it, an unindexed root-level pitch document invites the exact rewrite the owner
  declined. **Delivered** as the header note on `revizeUI.md`.

Commits: one `feat` commit for 0.1–0.3, one `docs` commit for 0.4. **Version numbers are
assigned at commit time, not in this plan** (per owner instruction).

---

## 5. Phase A — analysis result visualisation

All four steps render data that already exists. Each is independently shippable and each is a
template change plus a bounded addition to `static/app.js`. Touch points per step:
`templates/partials/job_detail.html`, `static/app.js`, `static/app.css`.

- [x] **A1 Speaker timeline on the waveform** — the centrepiece, highest value.
  **Delivered:** the timeline is a dedicated strip under the waveform, drawn as plain
  positioned elements from `speakers[].segments[]` (fallback `segments[]`), coloured per
  `speakerLabel` with the `identity` (or a readable "Konuşmacı N") as a text label and the
  time range in the tooltip. It uses only the server-rendered payload and the native
  `<audio>` duration, so it renders with no optional library at all.
  **Note — wavesurfer's regions plugin was evaluated and rejected.** It attaches as
  `WaveSurfer.Regions` (not its own global), the core bundle assigns `window.WaveSurfer`
  unconditionally so load order is a hazard, the API needs an explicit `registerPlugin()`
  call, and in 7.8.6 the rendered region elements have empty class names and are not
  reachable for styling or testing. Drawing the strip directly removes all four problems
  and one CDN dependency.
- [x] **A2 Transcript with click-to-seek.**
  **Delivered:** `transcript.segments[]` is grouped into utterances on a 0.6 s gap by a Jinja
  filter (`utterances`) and rendered as a server-rendered list where each line is a real
  `<button>` carrying `data-seek`; clicking it moves the native audio element (clamped to the
  track) and the optional waveform follows through the existing `timeupdate` bridge.
  **Deviation from the original step, deliberate:** it was specified as a two-column
  caller/agent chat. `TranscriptSegment` (`sa_stt/base.py`) carries only start, end, text
  and confidence — no channel and no speaker — so that layout is **not derivable from the
  payload**. It is a data gap, not a UI choice; a two-column view would need the STT layer to
  emit channel attribution first. Until then a timestamped, clickable list is the honest
  rendering.
- [x] **A3 Emotion / sentiment timeline.**
  **Delivered:** an emotion result renders a *Duygu analizi* block — dominant emotion and
  sentiment chips in the heading, a time-aligned sentiment strip (green/red/grey per
  `tracks[].windows[]`), and a timestamped window list. The list is server-rendered and is
  the accessible fallback; the strip needs no optional library, like the speaker timeline.
  **Deviation from the original step, deliberate:** it was specified as a Chart.js line/bar
  chart. Sentiment here is a per-window *label* over a time range, not a numeric series, so
  a bar chart of window indices would read worse than a strip that lines up with the speaker
  timeline above it. This also avoids a second CDN dependency.
  **Two payload shapes handled:** the standalone `emotion` operation returns the emotion
  object at the top level (`tracks`), while `process` nests it under `emotion`.
- [x] **A4 Identity gauge.**
  **Delivered:** a headline gauge showing the top-1 identity, its raw similarity, the
  metric and the MATCH/UNKNOWN decision. Rendered **entirely on the server** as a
  conic-gradient arc: the arc is `aria-hidden` and the score/identity/decision are real
  text, so the whole thing works with JavaScript disabled and every CDN blocked.
  **Deviation from the original step, deliberate:** it was specified as a Chart.js doughnut.
  A one-value arc does not need a charting library, and a server-rendered gauge has a
  stronger guarantee: the headline cannot be lost to a script failure.
  **Pre-existing gap found and fixed:** the result card only read `speakers`/`candidates`,
  but the `identify` operation returns `results[]`. An `identify` job therefore rendered
  *nothing* but raw JSON. A new `speaker_results` filter normalises all three envelopes, so
  the gauge, the match table, the score chart and the speaker timeline now work for
  `identify` as well as `process`. The match table also gained a Metrik column, which
  matters for the multi-metric `identify` result.

**Phase A adds no backend.** If a step reveals missing data, stop and re-plan rather than
widening the contract silently.

Commits: one `feat` commit per step (A1, A2, A3, A4), in order. Version numbers are assigned
at commit time.
Docs: `docs/interface/ui-standard.md` §8 extended with the new result surface; `docs/operations/known-limitations.md` note
that regions require the optional wavesurfer regions plugin.

---

## 6. Phase B — queue and real-time

Motivated by the single job slot, which is what 5–10 operators actually feel.

- [x] **B1 SSE job progress.**
  **Delivered:** the running card is wired to `data-job-stream`; JS opens
  `EventSource('/ui/jobs/{id}/events')` and uses it purely as a notification channel. On a
  terminal state it closes the stream and asks the server to re-render through the same
  HTMX partial endpoint, so the partial is never re-implemented in JavaScript (rule 6). The
  `hx-trigger="load delay:1s"` poll is gone. If the stream cannot be opened or drops, the
  poll is restored automatically, and streams are closed on `htmx:beforeCleanupElement` and
  `pagehide` so no connection leaks. A **Durumu yenile** link is the no-JS path.
  **Verified both ways:** one test asserts a request to `/events` really happens, that the
  card carries no poll attribute, and that the finished card is server-rendered; a second
  blocks `/events` entirely and asserts the card still reaches `completed`.
- [x] **B2 Slot ownership and an explicit busy message.**
  **Delivered:** a second heavy job is still refused (never queued), but the refusal is now
  operator copy in Turkish that names the holder — kind and current file — and points at the
  Jobs page. The job strip carries a "tek slot" note explaining why a new job cannot start.
  The machine-facing `JobBusyError` string stays English for the API contract (rule 10).
  **No queueing was added**, per `docs/interface/ui-standard.md` §5: no waiting room, no queue position.
  **Pre-existing bug found and fixed:** the strip read `active_job.get('current')`, but the
  job snapshot names the file `currentFile`. The current file had therefore never appeared
  in the strip or in the busy message. Both the template and the JS renderer now use
  `currentFile`.
- [x] **B3 Manual dark-mode toggle.**
  **Delivered:** a 44 px header toggle that publishes `aria-pressed` (dark active) and an
  `aria-label` naming the next action. The choice is stored in `localStorage`
  (`sesatlas-theme`) and applied as `data-theme` on `<html>`; with no stored choice the page
  follows `prefers-color-scheme` live, and an explicit choice is never overridden by a later
  OS change.
  **The OS path still works with no JavaScript:** the dark palette remains a CSS media
  query, and the colours were moved into `--dark-*` custom properties so the OS media query
  and the explicit `data-theme="dark"` rules resolve the same palette from one place. The two
  trigger blocks must be kept in sync, which is called out in the CSS comment.

Commits: one `feat` commit per step (B1, B2, B3), in order. Version numbers are assigned at
commit time.

---

## 6a. Phase C — shell and chrome

Not part of `revizeUI.md`; these came out of the UI review that was folded into
`docs/interface/ui-standard.md` §8. Recorded here so the plan stays the single ledger of what
the shell does and does not have.

- [x] **C1 Turkish/English language switch.**
  **Delivered:** the whole operator chrome is localised — every template, the HTMX-swapped job
  partial, and the strings `app.js` writes — into a 328-key catalogue in
  `src/sa_app/ui/i18n.py`. Turkish stays the source language and the lookup
  fallback, so a missing entry degrades to readable Turkish, never to a raw key.
  **Translated presentation only.** API paths, payload fields, configuration keys *and their
  values*, job `kind`/`state`, speaker types and CSV headers stay English, because scripts,
  logs and API clients read them (rule 10). Operator-entered data is never translated.
  **Server-rendered, not a client swap.** Rule 6 makes the server HTML the single source of
  truth, a browser-side swap would leave the page half-translated without JavaScript, and it
  would need the shared client store rule 4 forbids. `app.js` reads the resolved catalogue
  from a JSON blob the shell and the swapped partial both inject, with a Turkish fallback map.
  **Works without JavaScript:** the switch is two plain links to `GET /ui/lang/{locale}?next=…`
  that set the `sesatlas-lang` cookie and 303 back. `next` is validated same-origin.
  **Bug found on the way:** five HTMX partial render paths bypassed `_context()` and would
  have raised `t is undefined`; they now share one `_partial()` helper.

- [x] **C2 Workspace source readiness and catalog coverage.**
  **Delivered:** the workspace hero carries the readiness figures beside the primary
  action — `Kaynak: ready/total hazır` over the visible sources, and
  `Katalog: covered/total konuşmacı` counting active speakers with at least one profile.
  Coverage is read inside the runtime lease and degrades to `Katalog: okunamadı` when the
  runtime is unreachable, rather than failing the page.
- [x] **C3 Recent-result summary on the workspace.**
  **Delivered:** a card in the workspace grid links to the newest completed durable job
  that carries a result, so an operator can resume without opening Jobs. It reads
  `JobStore` rather than the live manager, so the summary survives a restart; with no
  completed result it shows an empty state that links to Jobs.

The two review observations that C1 left open are now delivered as C2 and C3; no items
remain deferred.

Commits: one `feat` commit per step, in order. Version numbers are assigned at commit time.

---

## 7. Phase D — decision-gated (BLOCKED, do not start)

These need owner answers. Each is **backend work first**; none benefit from a frontend rewrite.
The plan deliberately leaves them open rather than assuming.

- [ ] **D1 TTS laboratory.** Currently **zero** implementation — only `docs/plans/tts.md`
  (401 lines) and an optional runtime. Needs: synthesis service, `POST /v1/synthesize`,
  config block, isolated worker, then the screen.
  *Gate question:* is TTS actually required at the company, or is it inherited from
  `revizeUI.md`? If not required, drop it. If required, it is a multi-commit project
  (backend → config → API → UI) and should be planned separately.
- [ ] **D2 Netgsm call queue + webhook + toasts.** Today there is **no** Netgsm ingestion —
  only CLI-level GSM folder analysis (`cli/main.py:87-96`). A call queue implies a new
  ingestion path, a new persistence concept, and a "new call arrived" notification.
  *Gate question:* is Netgsm a hard source requirement, or is an operator pointing a source at
  a recording folder sufficient? The latter is already implemented and would remove this item
  entirely.
- [ ] **D3 Two-waveform file comparison.** `identify`/`verify` compare a query against enrolled
  profiles. There is **no** file-vs-file endpoint, so this needs a small new backend contract
  plus a screen.
  *Gate question:* worth the new contract, or is single-file analysis enough?
- [ ] **D4 Browser authentication.** Currently none for the browser; `docs/interface/ui-standard.md` §8
  lists session-cookie auth and role enforcement as explicitly out of scope. Bearer API
  behaviour is unchanged. Acceptable on a trusted LAN.
  *Gate question:* do you want a simple session login, or is trusted-LAN-only acceptable?
  (Recommendation: leave out of scope unless the install is shared beyond one company.)

### Live STT (`/v1/stream`) — deliberately not planned

`revizeUI.md` §2A asks for a "Canlı Analiz" screen driven by a live word stream. The
WebSocket exists but is **hard-wired to 8 kHz / 2 channels / PCM16LE**
(`sa_app/streaming/live_stream.py`) and the pipeline runs `channel_mode=split_channels`. A browser
microphone is **mono**, so a browser page cannot exercise the actual capability — it would
have to duplicate one channel into both, which makes diarization meaningless. The real feed
for this endpoint is telephony/Netgsm, which is D2. **Recommendation: do not build a browser
live-STT screen; if a demo is wanted, drive `/v1/stream` from a script or a two-channel test
file instead.**

---

## 8. Verification matrix

| Step | Primary check |
|---|---|
| 0.1 / 0.2 | Playwright: page still usable with **all** jsdelivr requests blocked |
| 0.3 | Loader resolves `RegionsPlugin` or degrades silently |
| A1 | Playwright: region count == payload segment count; labels carry identity |
| A2 | Playwright: clicking a transcript segment moves `audio.currentTime` |
| A3 | Playwright: canvas renders, window count == payload |
| A4 | Playwright: gauge similarity + decision match payload |
| B1 | Playwright: SSE-driven updates; terminal render once; no leaked connection |
| B2 | Unit + Playwright: busy rejection is explicit, not a hang |
| B3 | Playwright: toggle persists; OS change does not override an explicit choice |
| C1 | Playwright: switch translates the shell, persists across pages, works as a plain link; unit: no template or JS key is missing from the catalogue, no English entry contains Turkish characters, no off-site redirect |

Every step additionally runs: `pytest tests/unit`, `ruff check .`, `mypy`.
Phase A–B steps run `tests/integration/test_ui_smoke.py`.

---

## 9. Risks

- **R1 CDN/vendoring drift.** Mitigated by 0.1 recording source + version + license and a
  reproducible script. Do not hand-edit vendored files.
- **R2 htmx and Alpine remain CDN in Phase 0.** If the install must work fully offline, they
  must also be vendored. This is a deliberate deferral: it is a one-line extension of 0.1
  once decided. *Confirm whether the target install is air-gapped.*
- **R3 `waveform.getDuration()` is async.** A1 must handle the not-yet-ready case or regions
  will be placed against a zero duration. Cover in the A1 unit test.
- **R4 Playwright/CDN flakiness in CI.** Steps 0.1+ should make the suite independent of the
  network; until then, treat CDN-dependent assertions as environment-sensitive.
- **R5 Scope creep into a rewrite.** The single largest risk to this plan. Phase boundaries
  are the control: if a step appears to need a build step or a new framework, that is a signal
  the step is mis-scoped — re-plan, do not adopt.
- **R6 `emotion` is often disabled in the demo profile**, so A3 tests need a config with
  emotion enabled or a fixture override.

---

## 10. Versioning and ordering

**No version numbers are planned here.** Per owner instruction, the version is decided at
commit time from the change type (`feat` → minor, `fix`/`test`/`docs`/`maint` → patch), and
`scripts/bump_version.py bump` assigns it.

**Ordering (owner-decided, now history):** this UI plan ran to Phases A–C first, then the
engine-separation restructuring relocated `ui/`, `api/` and `static/` into the `sa_app`
package with a plain `git mv`, so the finished UI work moved along without a re-path. Any
step still open in Phase D must be written against the `sa_app/` paths, not the pre-split
ones.

**Compliance:** `docs/interface/ui-standard.md` is the governing UI standard. Every step here must obey its
hard rules — in particular rule 1/2 (native form and fallback paths keep working), rule 3
(optional libraries fail silently, never break the page), rule 4 (no client framework or
global store), and rule 6 (server-rendered HTML stays the single source of truth; do not
re-implement a partial in JavaScript).

**Deferred UX observations:** none remain. The two observations recorded after the language
switch — a recent-result summary on the workspace for resuming without opening Jobs, and
source readiness / catalog coverage beside the primary action — are delivered as C2 and C3
in §6a.

Phase D remains unstarted until its gate questions are answered.
