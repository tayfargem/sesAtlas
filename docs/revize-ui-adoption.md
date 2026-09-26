# Plan — adopt `revizeUI.md` features without a frontend rewrite

Target repo: `/home/tyf/spid/sesAtlas`
Baseline at plan time: `0.50.1` (commit `8329c38`), working tree clean.
Status: **awaiting approval**. Phases A and B are ready to execute; Phase D is blocked on four owner decisions.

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

`docs/obey_UI.md` **remains the governing document** and needs no change. `revizeUI.md` is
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

## 2. Verified enabling facts

These were checked in the current tree. Do not re-derive them; do not assume the old
Python-generated UI (retired in `0.50.0`) still exists.

**The backend already produces everything the analysis screen needs.** It is currently
dumped into a raw `<pre>` in `templates/partials/job_detail.html:55-58`.

| Needed for | Payload key | Source |
|---|---|---|
| Per-speaker timeline regions | `speakers[].segments[].{startSeconds,endSeconds}` | `SpeakerResult.segments` populated at `identification.py:83,107`; camelCased by `api/serializers.py:48-65` |
| Speaker-labelled regions (dedicated op) | `segments[].{speakerLabel,startSeconds,endSeconds}` | `api/inference_worker.py:72-73` |
| Transcript with click-to-seek | `transcript.segments[].{startSeconds,endSeconds,text,confidence}` | `stt/base.py:6-11`, `serializers.py:68-69` |
| Emotion/sentiment timeline | `tracks[].windows[].{startSeconds,endSeconds,summary.dominantSentiment}` (standalone op) or `emotion.*` (embedded in `process`) | `domain/models.py:123-149`, `inference_worker.py:74-77` |
| Identity gauge | `speakers[].{identity,similarity,decision}` | already partially charted |
| Domain model contract | `DiarizedSegment`, `SpeakerResult`, `EmotionTrackResult`, `TranscriptSegment` | `domain/models.py:51-53, 81-95, 123-149`, `stt/base.py:6-11` |

**Infrastructure that exists but is unused by the browser:**

- SSE job stream: `GET /ui/jobs/{job_id}/events` — `api/routers/ui.py:1164-1188`. Emits the
  **full job snapshot JSON**, change-detected, 1 s, terminates on terminal state. No client.
- Live STT WebSocket: `GET /v1/stream` — `api/app.py:2211-2349`. Live STT + emotion windows.
  No client. **Hard-wired to 8 kHz, 2 channels, PCM16LE** (`audio/live_stream.py:20-23`) —
  see the caveat in §7.
- Vendored frontend assets: **none**. All five libraries load from jsdelivr —
  `templates/base.html:8-12`, `static/app.js:6-7`.

**Constraint that shapes prioritisation:** `JobManager` is a **single-slot** job store
(`docs/known-limitations.md:38`). With 5–10 operators this — not the frontend — is the real
contention point, which is why Phase B is about queue visibility.

**Wavesurfer regions plugin is a clean drop-in:** `wavesurfer.js@7.8.6/dist/plugins/regions.min.js`
is a **UMD** build (11,953 bytes) exposing `window.RegionsPlugin`, the same shape as the
`dist/wavesurfer.min.js` the app already loads. It can be added to the existing lazy
script-tag loader in `static/app.js:5-26`. There is no ESM/UMD interop problem.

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

## 4. Phase 0 — offline resilience and vendor hygiene

**Why first:** every later step loads JS from a CDN. A company install that is offline or
behind a filtering proxy would silently lose waveform, chart and HTMX. Fixing this first means
A1–A4 develop against local assets instead of a network dependency. It *removes* complexity.

- [ ] **0.1 Vendor the two optional libraries.** Download
  `wavesurfer.min.js`, `plugins/regions.min.js`, `chart.umd.min.js` into
  `src/speaker_recognition/ui/static/vendor/`, with a short `VENDOR.md` recording source URL,
  version, and license. Add a `scripts/vendor_ui_assets.py` helper so the pin is auditable and
  reproducible rather than a mystery blob. Keep the CDN path as an automatic fallback if a
  vendor file is absent, so a source checkout without the files still works.
  Touch: `static/app.js:5-26`, `templates/base.html:11-12` (htmx/alpine stay CDN for now —
  see Risk R2), new `static/vendor/`, new script.
  **Verify:** `ruff check .`, `mypy`, `tests/unit`, plus a Playwright test that loads
  `/ui/analyze`, blocks all jsdelivr requests via route interception, and still renders the
  native `<audio>` and result table.
- [ ] **0.2 Point the lazy loader at local vendor paths first.**
  **Verify:** same Playwright offline test passes with vendor files present; wave/chart still
  render.
- [ ] **0.3 Cover regions plugin availability in the loader** (needed by A1).
  **Verify:** loader unit-testable assertion that `RegionsPlugin` resolves or degrades.
- [ ] **0.4 Record the `revizeUI.md` disposition** — add a short header note to
  `revizeUI.md` that §1/§3-Faz-1 are rejected and why, pointing at `docs/obey_UI.md` and this
  plan. Prevents the next reader from starting a rewrite.
  Touch: `revizeUI.md`, `docs/plan_us.md` (status pointer).
  **Verify:** docs-only, no gate beyond `ruff`/`mypy` unaffected.

Commits: one `feat` commit for 0.1–0.3, one `docs` commit for 0.4. **Version numbers are
assigned at commit time, not in this plan** (per owner instruction).

---

## 5. Phase A — analysis result visualisation

All four steps render data that already exists. Each is independently shippable and each is a
template change plus a bounded addition to `static/app.js`. Touch points per step:
`templates/partials/job_detail.html`, `static/app.js`, `static/app.css`.

- [ ] **A1 Speaker timeline on the waveform** — the centrepiece, highest value.
  Read `speakers[].segments[]` (fallback `segments[]`), derive total duration from
  `waveform.getDuration()`, build one `RegionsPlugin` region per segment, colour by
  `speakerLabel`, and map `identity` into the region label. Handle the mono case where a
  speaker label repeats. Must not regress the native `<audio>` fallback when the plugin or
  CDN is unavailable.
  **Verify:** new Playwright test — enroll + analyze `process`, assert region count equals the
  number of segments in the payload and that labels carry the identity; plus a unit test on
  the payload→region mapping helper.
- [ ] **A2 Transcript with click-to-seek** — render `transcript.segments[]` as a
  chat-style two-column block (channel/labelled side vs the other). Clicking a segment seeks
  the player to `startSeconds`. Group segments into utterances on a gap threshold rather than
  rendering every word.
  **Verify:** Playwright test on the `transcribe` operation asserting click-to-seek sets
  `audio.currentTime` within tolerance.
- [ ] **A3 Emotion / sentiment timeline** — Chart.js line or stepped bar over
  `tracks[].windows[]` plotting `startSeconds`/`endSeconds` against dominant sentiment, plus a
  summary chip. Reuse the existing chart bootstrap and the existing
  `bail on non-finite` guard.
  **Verify:** Playwright test on the `emotion` operation asserting the canvas renders and the
  window count matches the payload.
- [ ] **A4 Radial identity gauge** — replace/augment the flat bar with a Chart.js doughnut for
  the top-1 similarity and decision. Keep the existing candidate bar chart for the full list;
  the gauge is the headline.
  **Verify:** Playwright test asserting the gauge renders the payload similarity and the
  decision badge matches.

**Phase A adds no backend.** If a step reveals missing data, stop and re-plan rather than
widening the contract silently.

Commits: one `feat` commit per step (A1, A2, A3, A4), in order. Version numbers are assigned
at commit time.
Docs: `docs/plan_us.md` extended with the new result surface; `docs/known-limitations.md` note
that regions require the optional wavesurfer regions plugin.

---

## 6. Phase B — queue and real-time

Motivated by the single job slot, which is what 5–10 operators actually feel.

- [ ] **B1 Adopt the existing SSE stream for job progress.** Use
  `EventSource('/ui/jobs/{id}/events')` for change notification and let **HTMX render** the
  result (on terminal state, refresh the existing `job_partial`). Deliberately do **not**
  re-implement the partial in JavaScript — server-side rendering stays the single source of
  truth. Replaces the `hx-trigger="load delay:1s"` poll in `job_detail.html:2`. Must close the
  `EventSource` on terminal state and on `htmx` teardown to avoid leaking connections.
  **Verify:** Playwright test asserting progress updates arrive via SSE and the terminal
  render happens; unit test that the partial no longer self-polls while running.
- [ ] **B2 Queue visibility and ownership.** Given the single slot, show: who/what owns the
  slot, and what the requesting operator is told when it is busy. Minimum viable: surface the
  active job's kind/owner/queue position in the job strip and in the "busy" error path. Do
  **not** build a general queueing system — that is Phase D territory if ever needed.
  **Verify:** unit tests for the busy-rejection message; Playwright test that a second
  concurrent request is refused with a clear message rather than hanging.
- [ ] **B3 Manual dark-mode toggle.** Today dark mode is `prefers-color-scheme` only
  (`app.css:883-922`), with no override. Add a `data-theme` override + toggle in the header,
  persisted in `localStorage`, defaulting to the OS preference. This is the one
  `revizeUI.md` §2 item that is pure presentation.
  **Verify:** Playwright test — toggle persists across reload; explicit choice survives an OS
  `prefers-color-scheme` change; `aria-pressed` reflects state.

Commits: one `feat` commit per step (B1, B2, B3), in order. Version numbers are assigned at
commit time.

---

## 7. Phase D — decision-gated (BLOCKED, do not start)

These need owner answers. Each is **backend work first**; none benefit from a frontend rewrite.
The plan deliberately leaves them open rather than assuming.

- [ ] **D1 TTS laboratory.** Currently **zero** implementation — only `docs/plan_tts.md`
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
- [ ] **D4 Browser authentication.** Currently none for the browser; `docs/plan_us.md:69-72`
  lists session-cookie auth and role enforcement as explicitly out of scope. Bearer API
  behaviour is unchanged. Acceptable on a trusted LAN.
  *Gate question:* do you want a simple session login, or is trusted-LAN-only acceptable?
  (Recommendation: leave out of scope unless the install is shared beyond one company.)

### Live STT (`/v1/stream`) — deliberately not planned

`revizeUI.md` §2A asks for a "Canlı Analiz" screen driven by a live word stream. The
WebSocket exists but is **hard-wired to 8 kHz / 2 channels / PCM16LE**
(`audio/live_stream.py:20-23`) and the pipeline runs `channel_mode=split_channels`. A browser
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

**Ordering constraint (must be resolved before Phase 0 starts):** the engine-separation
restructuring ([`sesatlas-engine-split.md`](sesatlas-engine-split.md)) moves `ui/`, `api/`,
and `static/` into the `sa_app` package. Every step in this plan edits those paths. Run the
engine split first, then execute this plan against the new layout, or expect this plan's file
paths to change mid-flight.

Phase D remains unversioned and unstarted until its gate questions are answered.
