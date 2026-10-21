# Plan: Route the remaining enrollment and streaming surfaces through the inference executor

> **Status: delivered in 0.121.1–0.126.0.** This file records the design and reasoning; the
> shipped behaviour is documented in `docs/architecture/architecture.md` (inference
> isolation), `docs/operations/known-limitations.md` and `docs/interface/api-and-ui.md`.

## Goal

Close the last native-inference isolation gap. Today the supervised child (`sa_app.api.inference_executor`, `sa_app.api.inference_worker`) keeps native ONNX / sherpa-onnx / ctranslate2 code out of the
API worker for the one-shot analysis and single-file enrollment endpoints, but **four multi-file enrollment writer jobs** and the **two streaming surfaces** still run VAD + embedding in the API
process. A native crash on those routes takes the API worker down rather than a replaceable child. This plan routes all of them through the same executor, so every native-inference route survives a
child failure.

The current gap is stated in two places that must be updated as the slices land:
- `docs/architecture/architecture.md` §"Inference isolation (subprocess)" — the paragraph
  naming the writer jobs and the live `WS /v1/stream` emotion branch as still in-process.
- `docs/operations/known-limitations.md` — the residual-risk note for these routes (it is stamped
  0.118.2), plus its reference into `docs/interface/api-and-ui.md`.

## What the two remaining groups still need before they fit `run_operation`

The child protocol is **one-shot and call-and-return**: the parent writes one newline-delimited JSON ``envelope`` to the child's stdin, the child runs a single `run_operation` dispatch to completion
and answers with exactly one newline-delimited JSON `outcome` on stdout. That fits analysis and single-file enrollment. The remaining faces need one genuine protocol addition and one small routing
knob:

1. **Progress hand-back (writer jobs).** `/v1/enrollment/batch`, `/v1/enrollment/recording`,
   `/v1/enrollment/gsm-enroll` and `/v1/data-sources/{source_id}/enroll` are multi-file jobs
   governed by `JobManager` and must report per-file progress back to the UI while the operation
   is still running. There is currently **no child→parent progress channel**: the child answers
   only at the very end, so a writer job could not update its handle until it finished — which
   would lose the whole reason these routes stay in-process today.
2. **Per-request channel mode (`/v1/stream`, WS emotion).** The stream is a long-lived WebSocket
   that feeds PCM windows continuously (per-window `process`/`reset` dialect via
   `TelephonyLiveStreamHandler`) and scores emotion per window where `emotion=true`. There is no
   continuous native operation involved, though: each `process` is one `SpeakerEngine.process(path,
   metric)` on a buffered temp wav (then `reset`), and each emotion window is one
   `EmotionAnalysisService.analyze_audio(path, channel_mode="split_channels")`. What the stream
   needs is (a) to tell the child per request which channel mode to use — today the route builds a
   *copied* pipeline whose audio config forces `channel_mode="split_channels"` and
   `prefer_channel_separation=True`, and the child builds its engine once from a config snapshot —
   and (b) to bridge many one-shot requests over one long-lived connection. It does **not** need a
   bespoke streaming protocol or a child handler held open across windows.

The writer-job slices are gated on adding progress hand-back (Slice 1). The streaming slices are gated only on a per-request `channel_mode` knob (Slice 6) and otherwise reuse the ordinary one-shot
dispatch that the warm-worker pool already serves without re-paying model loads.

---

## Slice 0 — Groundwork: refactor the dispatcher into a per-family operation table

**Problem.** `run_operation` is one long `if` chain (`synthesize`, `enroll`, `gsm_analyze`, `enroll_detected`, `identify_metrics`, `identify`, `verify`, `process`, `diarize`, `emotion`, `transcribe`,
`embed`). Adding batch/datasource enrollment, gsm-enroll and stream operations to a monolithic chain is unmaintainable and defeats the "surgical" rule. Splitting the chain into a small per-family
table now, before touching any new surface, keeps the diff for every later slice a flat lookup instead of edits to a 200-line function.

**Do.**
- Extract the existing `if operation == "…"` bodies into one module of small dispatch functions
  (e.g. `sa_app/api/operations/{analysis,enrollment,.py}`), keyed by operation name in a
  `dict[str, Callable]` used by `run_operation`.
- Keep `run_operation` as the thin entry point that looks up the table; **no behaviour change**.
- Double-boundary note: this slice must not change `InlineExecutor`/`SubprocessExecutor` output;
  the existing param-passing and payloads stay identical.

**Why slice first.** It is a pure refactor with an unambiguous success check (bullet 6: prove it runs) and it prevents the later protocol slices from touching a growing `if` chain.

**Success check.** `make test-unit` green; the existing operation-unit and pipeline tests pass unchanged (no new behaviour). Add no new tests here beyond making sure the table dispatches identically —
the refactor is proven by the unchanged existing suite.

---

## Slice 1 — Protocol: child→parent progress hand-back (writer jobs)

**Problem.** The child can only answer once at the end of the operation. Write a progress protocol so a multi-file operation can report `(done, total, current, phase)` to the parent and through to the
`JobManager` handle while it runs.

**Do.**
- Give the child a second, event-oriented stdout channel (a distinct framing — e.g. a first
  byte/preamble on each line, or a sidecar FD/pipe writing newline-JSON progress events, whichever
  fits the existing single-queue reader in `_WarmWorker._drain_stdout` with the least churn; keep
  one `queue.Queue` so the read-loop invariants stay unchanged). Events are
  `{"kind": "progress", "done": n, "total": m, "current": "...", "phase": "..."}`.
- The writer job's `JobManager` handle is passed through the executor today only as an opaque
  `handle` used for `queued`/`running` state. Extend the parent-side worker loop so a worker that
  has been given a `handle` transforms each progress event into `handle.update(done=…, total=…,
  current=…, phase=…)` (mirroring the existing `_checkpoint_advance` / `_checkpoint_update` /
  `partial(…, handle)` plumbing in `routers/enrollment.py`).
- Worker-side: new operation handlers call a callback (a `progress_cb`) that emits these events;
  in the subprocess it writes them to the progress channel; in `InlineExecutor` the same callback
  calls `handle.update` directly so inline and subprocess modes stay identical (existing pattern:
  `run_operation` is shared by both).

**Constraint.** The envelope/outcome framing and the domain-error mapping must not change; only an optional progress channel is added. The parent must tolerate workers that never emit progress (older
behaviour still returns an outcome at the end).

**Success check.** A deterministic unit test drives a fake multi-item operation through the executor with a mock `handle` and asserts `handle.update` is called with increasing `done` and the final
`total`, in both inline and subprocess wiring, before the final outcome returns.

---

## Slice 2 — Writer job: `/v1/data-sources/{source_id}/enroll`

**Why first.** It is the smallest of the four writer jobs: `enroll_data_source(...)` builds a list of paths from a data-source inventory and feeds the per-file enrollment pipeline with a `handle`. No
upload handling, no manifest parsing — the simplest proving ground for the progress protocol end to end.

**Do.**
- Add an `enroll_data_source` operation to the dispatcher table that walks the inventory (in the
  child), enrols each file with the progress callback from Slice 1, and returns the serialized
  result.
- The router builds an `InferenceRequest` (reusing/extending its fields — likely `directory` +
  `source_id` travel as the existing string fields) and blocks on
  `executor.run(request, config=…, handle=handle)`; the handle now both marks queued/running and
  receives progress events.
- Keep the 404-`KeyError` and 422 boundary behaviour the route already defines.

**Success check.** A unit test runs the path with a fake services tree + fake handle in inline mode and asserts progress `handle.update` calls and the returned payload; a subprocess-mode smoke test
asserts identical payload and progress. Existing enrollment route tests keep passing.

---

## Slice 3 — Writer job: `/v1/enrollment/recording`

**Do.**
- Add a `recording_enroll` operation (or extend `enroll`) that takes the single uploaded path and
  `recording_id`/`display_name`, splits per `enrollment.register_recordings_split`
  (multi-speaker `544111_s1`, `_s2`, …), and reports progress with the Slice 1 callback. This is
  effectively single-file but still reports the split/enrol phases.
- Router: `temp_upload_file(...)` → build `InferenceRequest` → `executor.run(..., handle=handle)`;
  preserve the existing 422 mapping for `EnrollmentValidationError`/`SpeakerRecognitionError`.

**Success check.** Inline-mode unit test asserts split ids and progress; existing recording tests pass. Verify the `register_recordings_split` on/off branches both run in the child.

---

## Slice 4 — Writer job: `/v1/enrollment/batch`

**Do.**
- This is the largest writer job (upload staging + manifest/external-mapping parsing + per-file
  enrollment). Keep the **upload and manifest/materialization in the API process** (it is bounded,
  not native inference), then hand the resolved upload root + source metadata to a new
  `enroll_batch` operation in the child that enumerates entries and enrols each with the progress
  callback (matching the current `_run_enroll_batch(...)` loop).
- The `fixed_channel_index` and source-type branches carry over into the child operation; the
  router keeps the `413`/duplicate-path/`422` validation that already runs before staging.

**Success check.** Inline-mode unit test drives a small manifest + uploaded files and asserts per-entry progress and ordering; existing batch-enrollment tests pass. Subprocess smoke test asserts
identical output.

---

## Slice 5 — Writer job: `/v1/enrollment/gsm-enroll`

**Do.**
- Add a `gsm_enroll` operation in the child that scans the (already `ensure_allowed_data_path`-
  validated) `directory`, builds the diarized speaker candidates, and enrols them with the
  progress callback and the `split`/`phoneNumbers` options from `ApiGsmEnrollConfig`.
- Router: validate the directory in the API process (as today), build the `InferenceRequest`, then
  `executor.run(..., handle=handle)`; keep the 422 mapping for
  `EnrollmentValidationError`/`OSError`/`ValueError`. (Note `/v1/enrollment/gsm-analyze` is already
  routed in 0.117.6 and is not part of this work.)

**Success check.** Inline-mode unit test asserts progress and payload; `gsm-enroll` route tests keep passing.

---

## Slice 6 — Routing knob: per-request `channel_mode` (streaming)

**Problem.** The stream and its emotion branch are genuinely one-shot file-path operations, but they must tell the child to use `split_channels`. Today the route builds a *copied* pipeline whose audio
config forces `channel_mode="split_channels"` and `prefer_channel_separation=True`; the child builds its engine once from a config snapshot, so that variant has to travel per request.

**Do.**
- Add a `channelMode` field to the request envelope / `InferenceRequest` (the envelope already
  carries `mode`; add `channelMode` alongside it). The child applies it by building the stream
  variant of the pipeline *inside the child* (the same `config.audio.model_copy(...)` the route does
  today) rather than in the API process.
- Add a small `stream_process` dispatch (or extend `process`) that accepts the temp-wav path the WS
  writes, applies the request `channel_mode`, runs one `SpeakerEngine.process`, and returns the same
  payload the in-process handler returns. Emotion already has a one-shot `emotion` operation —
  extend it (or reuse it) to honour `channelMode="split_channels"` when present.
- **No** long-lived child handler and **no** stream-out channel: each WS window becomes an ordinary
  one-shot `run()`. Warm workers already persist across requests, so repeated per-window calls pay
  no model load.
- Preserve the WS auth/rate-limit middleware-equivalent checks that `live_stream` already applies by
  hand (browser-token fallback, `4401`/`4429` close codes) — those stay in the API process and are
  not part of the routed operation.

**Success check.** A deterministic test asserts that a `channelMode="split_channels"` envelope makes the child produce the same payload as the in-process copied-pipeline handler, and that a plain
(unset) `channel_mode` leaves the existing one-shot operations byte-identical.

---

## Slice 7 — Stream: bridge `/v1/stream` + the WS emotion branch

**Do.**
- Keep the WS lifecycle in the API process: `TelephonyLiveStreamHandler` buffering, the
  `emotion_queue` maxsize-1 backpressure, the generation guard (`handler.generation`) and
  `send_lock`. Only the native calls move out; no worker is held across windows.
- `process` command: the route writes the buffered PCM to a temp wav (as `handler.process` does
  today), issues a one-shot `stream_process` request with `channelMode="split_channels"` and the
  metric, and sends back `{"type": "result", ...}` from the child payload. Each `process`/emotion
  window is an independent `run()`.
- **Emotion branch:** the `emotion_worker` task keeps its backpressure/generation logic but, for each
  window, issues a one-shot `emotion` request with `channelMode="split_channels"` (round-tripping the
  window `startSeconds`/`endSeconds`/`sequence`) rather than calling `runtime.emotion.analyze_audio`
  in-process.
- Keep the lease guard in the API process; a mid-stream child crash or timeout surfaces as the
  existing WS `{"type": "error", ...}` / close path (mapped from
  `InferenceCrashError`/`InferenceTimeoutError`), never downing the API worker.

**Success check.** A subprocess-mode integration test (marker-gated) drives `process` then `emotion` windows and asserts the child-served results equal the in-process ones; inline mode stays
byte-identical. Confirm a mid-stream child crash maps to the WS error/close path rather than killing the API worker.

---

## Slice 8 — Docs + residual-risk close-out

**Do.**
- Update `docs/architecture/architecture.md` §"Inference isolation (subprocess)": move the four
  writer jobs and `/v1/stream` + emotion from "still run in-process" to "routed through the
  child" (with the progress hand-back and per-request `channel_mode` routing notes), and refresh
  the stamp.
- Update `docs/operations/known-limitations.md` and its reference in
  `docs/interface/api-and-ui.md` to drop the now-routed residual risk; refresh stamps.
- Remove the completed item from `docs/plans/TODO.md` **in the same commit** that finishes the
  last slice; then retire this plan into the matching cluster doc per `docs/plans/README.md`.

**Success check.** `make lint`, `make format`, `make type-check`, `make test-unit`, `make coverage` all green; `docs/plans/TODO.md` no longer lists the item; stamps refreshed.

---

## Ordering summary and dependencies

1. **Slice 0** (dispatcher table) — prerequisite refactor, no new surface.
2. **Slice 1** (progress protocol) — prerequisite for all four writer jobs.
3. **Slice 2 → 5** (writer jobs) — small-to-large; each depends only on Slices 0+1.
4. **Slice 6** (per-request `channel_mode` knob) — prerequisite for Slice 7.
5. **Slice 7** (stream + WS emotion bridge) — depends on Slice 6.
6. **Slice 8** (docs/TODO/plan retirement) — last.

## Explicit non-goals

- No change to the already-routed single-file endpoints (`/v1/enrollment` 0.116.16,
  `/v1/process/enroll` 0.117.4, `/v1/enrollment/gsm-analyze` 0.117.6).
- No change to upload/manifest materialization, inventory walking, or WS auth/rate-limit policy —
  those stay in the API process; only native inference moves to the child.
- No behavioural or payload change in `InlineExecutor` mode — inline and subprocess stay identical
  by construction for every routed surface.
