# Lessons learned

## Service life cycle

Swapping a service tree with an atomic reference change is not enough on its own. The
closable resources of the old tree — like the repository — must be kept alive with a lease
until the last request that started before the swap finishes. The configuration-file
preparation and the runtime swap phases must also be reported as separate outcomes.

## Local catalog durability

Interpreting a corrupt registry file as an empty catalog hides data loss. Schema validation,
quarantining the original file and the health warning must be used together; the process
lock does not provide multi-worker safety.

## Stereo channel semantics

Two physical channels do not mean two speakers. Automatic separation must use guards such as
energy and channel correlation, and a strict channel split must stay an explicit user
choice.

## Local inference must never run in the API process

Silent crashes of the `net::ERR_EMPTY_RESPONSE` kind — the uvicorn worker dying without
producing a response — usually come from native model code (sherpa-onnx, onnxruntime,
ctranslate2) executed directly inside the endpoint: a segfault or a CUDA abort cannot be
caught on the Python side and takes the worker down with it. The remedy is not "better error
handling", it is containment: move the heavy inference to a supervised child process
(default `api.inference_executor=subprocess`), schedule and map the result with a sane
budget; the dying child loses only that one request. Report errors on the response with an
`X-Request-ID` correlation identifier. Unbounded "run-on-the-whole-file" steps (full-file
diarization) should be bounded not only with a child process but also with a ceiling
parameter (`diarization.max_stream_seconds`).

## Module-level caches must be born thread-safe

Shared module-level mutable caches in the API (e.g. a global `dict` like
`matching._simhash_cache`) race on a multithreaded path. Reaching for `threading.Lock` (or
`functools.lru_cache` on CPython) from the start is nearly free; wrapping later can force a
change to the usage contract.

## Unit contract in drawing APIs (WaveSurfer seekTo/setTime)

In WaveSurfer 7 `seekTo()` takes a 0–1 progress fraction, not absolute seconds; for absolute
time there is `setTime()`. Passing the second value from the `timeupdate` event of the
audio `<audio>` element to `seekTo()` inflated the progress layer's width and `clip-path`
polygon by the second value (a 2-second clip at 1.25 s → `125%` instead of `62.5%`), making
the played part of the waveform invisible. Lesson: there is an implicit unit/scale contract
between a third-party visualization and your own DOM; two close-named accessors (`seekTo` /
`setTime`) can take different units. Verify not only the "ready" moment but a sample in the
middle of playback — a wrong unit usually shows up as an obvious overflow like `>%100` width.

## The native `<select>` popup freezes the X11 compositor

The symptom "selecting from the dropdown on the Sources page pushes Xorg to 100% and it
does not drop until the page is refreshed/closed" points at the browser's X11 compositor, not
an application JS/CSS loop. The decisive hint: **killing the application server does not
stop the loop** — the loop is not in the page content but in the browser's own process.
Reason: when a native `<select>` opens, Chromium creates a separate X11 override-redirect
window (the overlapping popup) to list the options; on some driver/compositor combinations
this window locks into a redraw loop and forces the X server to consume. Under
headless/Xvfb (the default and `--disable-gpu` software raster, high DPI included) the same
action measured CPU ~0; so the loop cannot be produced in the sandbox. The independence
from the source size and "lasts until refresh" eliminate both the data scan and the
application state. Remedy: draw the option list inside the page on pointer devices
(`bindCustomSelects`), so that X11 window never appears; keep the native control on touch.
Lesson: even if application code cannot "see" an OS-window loop, the application can
eliminate the root cause by never opening that window; measuring which layer (viewer or X)
was burning via `/proc/<pid>/stat` narrowed the hypothesis to here.

## Infinite-loop audit: static sweep and instrumentation run together

The "is there an infinite loop" question is answered by the union of two half-proofs.
(1) **Static sweep**: `while`/`for(;;)`/`setInterval`/`requestAnimationFrame` in JS,
`@keyframes`/`will-change` in CSS, every `while` block in Python and `sleep`/`Event`/
`Condition` usages are listed. In this application the frontend had a **single**
`setInterval` (the 5-second job-strip poll) and no `while`/rAF/animation at all; on the
backend every `while` either terminates by its structure (bucketting loops grow the bucket
count, union-find links the root, queue draining is bounded by `maxsize=1`) or waits
**blocked** on a synchronization primitive — `Condition.wait(timeout=…)` is not busy
waiting, it releases the lock and sleeps. Forward-stepping window loops (`window_bounds`,
`emotion_windows`) terminate only thanks to Pydantic's `gt=0` validation: **a
client-supplied value must never reach such a loop.** (2) **Runtime instrumentation**:
`setTimeout`/`setInterval`/`requestAnimationFrame` are patched before the page scripts and a
`PerformanceObserver('longtask')` is attached; then every page is measured at idle (target:
0 rAF/s, 0 long tasks, stable DOM/heap), an `htmx:afterSwap` storm is triggered (the
timer must **not double** — after 5 restarts still exactly 1 interval) and the dropdowns are
toggled open/closed. Re-attaching the measurement counters after page load resets the
accumulated counts; the instrumentation must be installed once with `add_init_script`.

The audit's concrete finding: when an open `<select>` is swapped out by HTMX, the in-page
option list stays ownerless (hanging on screen until an outside click reaches its owner).
Attaching a cleanup into the already-used `htmx:beforeCleanupElement` hook is the root fix —
cleanup for everything leaving the DOM is collected in one place. Also, in the ARIA combobox
pattern that replaces a native `<select>`, the focus stays on the `select`; to let the
screen reader announce the highlighted option, options need `id`s and the focused element
must track `aria-activedescendant` (the native control does this by itself, the fallback
never does).
