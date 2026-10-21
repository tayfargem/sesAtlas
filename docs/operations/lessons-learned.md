# Lessons learned

## Service life cycle

Swapping a service tree with an atomic reference change is not enough on its own. The closable resources of the old tree — like the repository — must be kept alive with a lease until the last request
that started before the swap finishes. The configuration-file preparation and the runtime swap phases must also be reported as separate outcomes.

## Local catalog durability

Interpreting a corrupt registry file as an empty catalog hides data loss. Schema validation, quarantining the original file and the health warning must be used together; the process lock does not
provide multi-worker safety.

## Stereo channel semantics

Two physical channels do not mean two speakers. Automatic separation must use guards such as energy and channel correlation, and a strict channel split must stay an explicit user choice.

## Local inference must never run in the API process

Silent crashes of the `net::ERR_EMPTY_RESPONSE` kind — the uvicorn worker dying without producing a response — usually come from native model code (sherpa-onnx, onnxruntime, ctranslate2) executed
directly inside the endpoint: a segfault or a CUDA abort cannot be caught on the Python side and takes the worker down with it. The remedy is not "better error handling", it is containment: move the
heavy inference to a supervised child process (default `api.inference_executor=subprocess`), schedule and map the result with a sane budget; the dying child loses only that one request. Report errors
on the response with an `X-Request-ID` correlation identifier. Unbounded "run-on-the-whole-file" steps (full-file diarization) should be bounded not only with a child process but also with a ceiling
parameter (`diarization.max_stream_seconds`).

## Module-level caches must be born thread-safe

Shared module-level mutable caches in the API (e.g. a global `dict` like `matching._simhash_cache`) race on a multithreaded path. Reaching for `threading.Lock` (or `functools.lru_cache` on CPython)
from the start is nearly free; wrapping later can force a change to the usage contract.

## Unit contract in drawing APIs (WaveSurfer seekTo/setTime)

In WaveSurfer 7 `seekTo()` takes a 0–1 progress fraction, not absolute seconds; for absolute time there is `setTime()`. Passing the second value from the `timeupdate` event of the audio `<audio>`
element to `seekTo()` inflated the progress layer's width and `clip-path` polygon by the second value (a 2-second clip at 1.25 s → `125%` instead of `62.5%`), making the played part of the waveform
invisible. Lesson: there is an implicit unit/scale contract between a third-party visualization and your own DOM; two close-named accessors (`seekTo` / `setTime`) can take different units. Verify not
only the "ready" moment but a sample in the middle of playback — a wrong unit usually shows up as an obvious overflow like `>%100` width.

## The native `<select>` popup freezes the X11 compositor

The symptom "selecting from the dropdown on the Sources page pushes Xorg to 100% and it does not drop until the page is refreshed/closed" points at the browser's X11 compositor, not an application
JS/CSS loop. The decisive hint: **killing the application server does not stop the loop** — the loop is not in the page content but in the browser's own process. Reason: when a native `<select>`
opens, Chromium creates a separate X11 override-redirect window (the overlapping popup) to list the options; on some driver/compositor combinations this window locks into a redraw loop and forces the
X server to consume. Under headless/Xvfb (the default and `--disable-gpu` software raster, high DPI included) the same action measured CPU ~0; so the loop cannot be produced in the sandbox. The
independence from the source size and "lasts until refresh" eliminate both the data scan and the application state. Remedy: draw the option list inside the page on pointer devices
(`bindCustomSelects`), so that X11 window never appears; keep the native control on touch. Lesson: even if application code cannot "see" an OS-window loop, the application can eliminate the root cause
by never opening that window; measuring which layer (viewer or X) was burning via `/proc/<pid>/stat` narrowed the hypothesis to here.

## Infinite-loop audit: static sweep and instrumentation run together

The "is there an infinite loop" question is answered by the union of two half-proofs. (1) **Static sweep**: `while`/`for(;;)`/`setInterval`/`requestAnimationFrame` in JS, `@keyframes`/`will-change` in
CSS, every `while` block in Python and `sleep`/`Event`/ `Condition` usages are listed. In this application the frontend had a **single** `setInterval` (the 5-second job-strip poll) and no
`while`/rAF/animation at all; on the backend every `while` either terminates by its structure (bucketting loops grow the bucket count, union-find links the root, queue draining is bounded by
`maxsize=1`) or waits **blocked** on a synchronization primitive — `Condition.wait(timeout=…)` is not busy waiting, it releases the lock and sleeps. Forward-stepping window loops (`window_bounds`,
`emotion_windows`) terminate only thanks to Pydantic's `gt=0` validation: **a client-supplied value must never reach such a loop.** (2) **Runtime instrumentation**:
`setTimeout`/`setInterval`/`requestAnimationFrame` are patched before the page scripts and a `PerformanceObserver('longtask')` is attached; then every page is measured at idle (target: 0 rAF/s, 0 long
tasks, stable DOM/heap), an `htmx:afterSwap` storm is triggered (the timer must **not double** — after 5 restarts still exactly 1 interval) and the dropdowns are toggled open/closed. Re-attaching the
measurement counters after page load resets the accumulated counts; the instrumentation must be installed once with `add_init_script`.

The audit's concrete finding: when an open `<select>` is swapped out by HTMX, the in-page option list stays ownerless (hanging on screen until an outside click reaches its owner). Attaching a cleanup
into the already-used `htmx:beforeCleanupElement` hook is the root fix — cleanup for everything leaving the DOM is collected in one place. Also, in the ARIA combobox pattern that replaces a native
`<select>`, the focus stays on the `select`; to let the screen reader announce the highlighted option, options need `id`s and the focused element must track `aria-activedescendant` (the native control
does this by itself, the fallback never does).

## Template and router extraction: when not to extract

A second full audit (2026-10-16, re-verified against 0.114.1) proposed extracting several duplicated blocks. Some were done; the following were evaluated and **declined**, and the reasoning is
recorded here so the same proposals are not re-raised:

- **`partials/reference_player.html`** (catalog `match_speaker` macro + job_detail candidate
  rows): the player/select/noscript block is not contiguous in job_detail — the candidate
  link sits *between* the play button and the select — so extraction would either change
  element order or split into two partials. Structural, not byte-identical; cost exceeds
  drift risk.
- **Source-context card** (enroll/analyze): the two copies are byte-identical through the
  `<dl>` and then diverge (each page keeps `<section>` open for its own form). An include
  would split an open tag; extraction requires restructuring to close the card before the
  page-specific parts. Low priority (~15 lines of identical `<dl>`).
- **Cutoff-effect table rows** (source_analysis + enroll_filter_preview): same four-row
  shape but different field namespaces (`thresholds.*` vs `evaluation.*`) and different
  labels. Extraction would require a normalised row list passed from each page — a
  Python-side builder for a template-only cosmetic.
- **Select-all button pair** (three sites): three different JS contracts
  (`data-select-scope` / `data-select-toggle` / `data-duplicate-select`). A shared partial
  would need a mechanism parameter and would hide which JS hook is in play.
- **Import staging core** (ui.py vs imports.py): the two surfaces share `fetch_url` /
  `stage_upload` already; only the call-site wiring and error mapping differ (JSON 4xx
  detail vs HTML redirect). A shared core would own only the fetch/stage invocation plus
  the size gate. **Decline criterion:** if the only benefit is the size check being in
  one place, leave it.
- **`_catalog_mutate`** (ten catalog mutation routes): three different exception contracts
  and mixed sync/async bodies — a uniform wrapper would silently change error semantics.
- **`_workflow_source_context` + runner skeleton**: the launch side is already unified; the
  runners share only a seven-line linear frame the benchmark runner cannot use.
- **Legacy no-id job controls into `_control_job_by_id`**: their failure text and
  post-action response differ (public v1 surface) — kept byte-for-byte via a separate
  `_control_primary_job`.
- **Truthy-string sets** across `ui.py`, `analysis.py`, `advanced_settings.py`: no
  layering-clean home (ui importing from api or vice versa); three one-line constants
  stay.

## Template and router extraction: when to extract

Extracted (and the pattern to follow):

- `partials/pagination.html` — identical 21-line nav, parameterised by `pager` payload and
  translated aria label (0.116.3).
- `partials/source_fields.html` — shared add/edit field group, prefill via `form_source`
  (0.116.3).
- `partials/reference_delete_button.html` — shared delete form, pre-set `speaker_id` /
  `reference_id` (0.116.11).
- `partials/source_picker.html`, `partials/config_summary.html` (0.111.x).
- Router helpers: `_find_source` / `_page_source`, `_gsm_speakers`, `_region_jobs(kind=None)`,
  `_checkpoint_*` (single home in workflows), `_control_primary_job`, `_intra_job_workers`,
  `AnalysisMetric` Literal as the metric vocabulary source.

Pattern: `{% include %}` with pre-set context variables (includes pass context; `{% import %}` does not). Verify render-equivalence with a whitespace-normalised diff before committing.

The running-job card froze at `Envanter taranıyor… 0 / 49` and only showed the completed result after a manual reload. The server was innocent: the job advanced, the SQLite `JobStore` snapshots were
fresh, and the SSE endpoint streamed a change per second — verified with curl and a real Chromium against a live uvicorn before touching any code. The bug lived in the degradation path: when the event
stream dropped mid-run (most commonly the stream loop's 600-iteration ≈ 10-minute cap, which a long real-model enrollment easily exceeds), the polling fallback armed `hx-trigger="load delay:1s"` and
called `htmx.process(card)`. htmx 2.0.4 fires a `load` trigger only while `!nodeData.firstInitCompleted`, and `deInitNode` deliberately preserves that flag across re-initialization — so a trigger
armed on a node that any earlier swap already initialized is a **silent no-op**. The first poll swapped in a new card, htmx initialized it by that very swap, and no later fallback ever fired again:
one poll, then a frozen card. Interval triggers (`every 1s`) have no such guard, re-arm on each swapped card, and stop themselves when the terminal card — which carries no stream hook — takes over.

Three debugging lessons from the hunt. (1) A symptom that "works in every test but fails for the operator" usually lives in a path the tests never exercise at realistic duration: every happy path
(fresh page, reload, jobs page, redirect flow, healthy SSE) passed, and the bug only appeared when the stream *dropped during a run long enough to need several fallback cycles*. (2) Starlette's
`TestClient` stalls on streaming SSE responses — the streaming generator never advanced while a background job ran, perfectly mimicking the operator's report, yet the same flow worked flawlessly
against real uvicorn. A repro that only reproduces in a test harness is evidence about the harness until it also reproduces through the real server stack. (3) A fallback test whose job finishes within
the first poll proves nothing about the fallback *staying* up: the pre-existing blocked-stream Playwright test passed on the buggy code because the one `load`-trigger poll was enough for its
millisecond job. Degradation paths need a workload that spans several degradation cycles — the regression test slows the enrollment so the card must be re-rendered by poll after poll to ever reach
`completed`.


## Executor routing: progress hand-back and per-request channel mode

The multi-file enrollment writer jobs and the `/v1/stream` emotion branch were the last native-inference
surfaces running in the API process. Routing them through the executor required two protocol additions:

- **Progress hand-back.** The child writes `{"__progress__": true, "done": n, "total": m, "current": "...",
  "phase": "..."}` lines to stdout; the parent's `_drain_stdout` detects the `__progress__` preamble
  and calls `handle.update(...)` instead of enqueuing the line. A `handle` is threaded through
  `execute_request` → `executor.run` → `_warm_run` → `pool.acquire` so a saturated pool flips the
  job to `queued` (not `running`) until a worker is acquired. Inline and subprocess modes stay
  identical because `run_operation` is shared by both.
- **Per-request `channel_mode`.** `InferenceRequest` carries an optional `channel_mode`; the
  envelope passes it as `channelMode`, and `op_process` / `op_emotion` apply it by building the
  split-channels pipeline variant inside the child (`config.audio.model_copy(...)`). A plain (unset)
  value leaves existing one-shot operations byte-identical. The `/v1/stream` `process` command and
  each emotion window become ordinary one-shot `run()` calls with `channelMode=split_channels`; the
  WS lifecycle, backpressure, generation guards and auth stay in the API process.
- **Non-goals (preserved).** Upload/manifest materialization, inventory walking, WS auth/rate-limit
  policy and temp-file cleanup stay in the API process; only native inference moves to the child.
  `InlineExecutor` and `SubprocessExecutor` stay byte-identical by construction. All slices shipped
  in 0.121.1–0.126.0.
