# SesAtlas issue log

Cross-session log maintained by the review plan: every verification or scan
session appends its findings here, ranked by severity. No entry is removed
until its fix lands in a reviewable commit. Documentation-vs-implementation
conflicts live separately in `docs/plans/issues.md`.

- **Session 1** (2026-10-04, verified commit `5d24a19`, version 0.91.2):
  parallel-execution verification and test coverage.
- **Session 2** (2026-10-08, verified commit `674a796`, version 0.95.2):
  full backend/frontend bug scan; see
  [docs/operations/bug-scan-2026-10-08.md](docs/operations/bug-scan-2026-10-08.md)
  for evidence and detail.
- **Session 1 Verification Re-Check** (2026-10-08, verified commit `7bb9657`, version 0.97.1):
  end-to-end CPU/CUDA execution verification, concurrency & boundary edge case analysis,
  and targeted test suite in `tests/unit/test_parallel_edge_cases.py`.

## Session 2 — findings

Full evidence in
[docs/operations/bug-scan-2026-10-08.md](docs/operations/bug-scan-2026-10-08.md).

### 🔴 S2-1 Reflected XSS via `speaker_id` in the reference-audio route — FIXED

`translate()` interpolates the user-controlled `speaker_id` into
"Unknown speaker: {names}" and `ui.py` returns it as a raw `HTMLResponse`,
bypassing Jinja autoescape. Executable on the default unauthenticated profile.
Fixed by HTML-escaping the raw-`HTMLResponse` sinks on that route (both the
unknown-speaker notice and the page-level exception detail). Regression guard:
`test_reference_audio_route_escapes_unknown_speaker_ids`.

### 🔴 S2-2 GSM split registration merges different people via colliding `recording_id` — FIXED

`register_gsm_recordings_split` derives the id from `path.parent.name` (the
nested container directory), not the phone folder, so `raw_wav_files/0001.wav`
under two phone numbers collides and `_resolve_persona_id` reuses the persona —
two callers silently merged into one speaker. Fixed by pairing each file with
its phone-number folder and deriving the id from that. Regression guard:
`test_register_gsm_recordings_split_ids_nested_recordings_by_phone`.

### 🔴 S2-3 Stray `</div>` in `job_detail.html` corrupts every non-transcribe result — FIXED

The `result-transcript` closing tag is emitted outside its `{% if transcript %}`
guard, popping `job-detail-body` early on identify/verify/process/emotion
results and breaking the page grid on full renders. Fixed by moving the closing
tag inside the guard. Regression guard:
`test_job_detail_without_transcript_keeps_divs_balanced`.

### 🟡 S2-4 Bearer-token brute force is never rate-limited (middleware order) — FIXED

Auth is registered outside the limiter, so 401s never consume rate-limit slots;
the Docker profile's stated protection goal is not met. Fixed by registering
the limiter after (therefore around) the auth middleware. Regression guard:
`test_failed_auth_is_rate_limited`.

### 🟡 S2-5 Temp-file leak in `POST /v1/enrollment` — FIXED

The upload list comprehension runs outside `try/finally`; a failed Nth upload
leaks files 1..N-1 in the system temp dir, unbounded. Fixed by saving the
uploads inside the try so the existing finally unlinks them. Regression guard:
`test_enrollment_cleans_uploads_when_a_later_file_is_rejected`.

### 🟡 S2-6 `/v1/stream` emotion worker death permanently deadlocks `process` — FIXED

The worker catches only two exception families; anything else kills it and the
next `process` blocks forever on `emotion_queue.join()`. Fixed by catching
`Exception` in the worker loop (an error frame is sent, `task_done()` still
runs, the socket keeps serving). Regression guard:
`test_stream_survives_an_emotion_worker_failure` (hangs on the unfixed code).

### 🟡 S2-7 `ServiceState.lease()` TOCTOU — FIXED

`get()` and the `_active` increment are not atomic; a concurrent config apply
can close the runtime an in-flight request is about to use. Fixed by performing
the lookup and the increment under one hold of the reentrant lock. Regression
guard: `test_lease_registers_before_apply_can_close_the_runtime`.

### 🟡 S2-8 Search rerank reads catalog maps outside the backend lock — FIXED

A search overlapping an enrollment rebuild can observe empty references and
silently drop the true match. Fixed by holding the (reentrant) backend lock
across the rerank loop; the lock now lives on the shared base class. Regression
guard: `test_search_rerank_is_atomic_with_a_concurrent_rebuild`.

### 🟡 S2-9 Invalid benchmark `metric` override raises uncaught `KeyError` → 500 — FIXED

`profile_for` runs before validation and `KeyError` is not caught; the created
job handle is never failed. Fixed: the smoke benchmark validates the metric
against the supported set and fails the job with a clean 422. Regression
guard: `test_builtin_smoke_rejects_unknown_metric_with_422`.

### 🟡 S2-10 `enrollment/recording` job is `controllable` but never checkpoints — FIXED

Stop marks the job cancelled while the enrollment runs to completion. Fixed:
`enroll_recording` gained a `progress_cb` invoked at every persona boundary,
wired to the job checkpoint. Regression guards:
`test_enroll_recording_reports_progress_and_stops_at_persona_boundary` and
`test_enroll_recording_reports_progress_without_callback_behaving`.

### 🟡 S2-11 Tk folder dialog blocks threadpool threads indefinitely — FIXED

Default-on plus the unauthenticated base profile lets concurrent calls starve
every sync endpoint. Fixed: the native dialog is single-flight — a request
while another dialog is open answers 409 `DIALOG_BUSY` instead of queueing a
blocked thread. Regression guards: `test_second_dialog_request_fails_fast_while_one_is_open`,
`test_dialog_lock_is_released_after_the_dialog_closes` and
`test_select_path_endpoint_answers_409_while_a_dialog_is_open`.

### 🟡 S2-12 Frontend medium batch — FIXED

Open-redirect bypass `/\evil.com` in `set_locale`; the
`allow_local_file_dialog` checkbox cannot be turned off from the admin form;
the catalog live search ignores `includeInactive`; the running-job card shows
no live progress over healthy SSE. The redirect guard, the checkbox
derivation and the SSE live progress were fixed by later feature work
(re-verified 2026-10-14 by observation); the catalog trigger scoping is fixed
now. Regression guard:
`test_catalog_live_search_trigger_covers_the_inactive_checkbox`.

### 🟢 S2-13 Frontend minor batch — FIXED

Raw exception text as HTML (404); unencoded `speaker_id` in a redirect query;
CSV formula injection in the job export. The exception sink was escaped with
the S2-1 fix; the redirect now uses `quote_plus` and the export sanitizes
every cell (`_sanitize_csv_cell`) — both re-verified 2026-10-14.

### 🟢 S2-14 Engine minor batch — FIXED

Enrollment cache ignores `channel_index` on hit (fixed — guard:
`test_enrollment_cache_separates_channels_of_the_same_file`); multi-stream
fallback bypasses `mono_merge` (fixed — guard:
`test_enrollment_fallback_honors_configured_mono_merge`);
`vad_levelled_copy` can attenuate (fixed — guard:
`test_vad_levelled_copy_never_attenuates_quiet_signal_with_loud_transient`);
calibration fingerprint omits two score-scale settings (fixed — guards:
`test_calibration_scope_tracks_score_scale_settings` and
`test_engine_checks_calibration_after_saturation_normalization`); SQLite
connection leaked on
`OperationalError` (fixed by later work, re-verified 2026-10-14).

### 🟢 S2-15 API minor batch — FIXED

Job stop/pause TOCTOU (fixed by later work, re-verified 2026-10-14); unreaped
worker on timeout (fixed — guard: `test_kill_reaps_the_child_process`); LRU
eviction resets limited clients' windows (fixed by later work, re-verified
2026-10-14); `?token=` in access logs (accepted as a documented browser
tradeoff — the header stays available to non-browser clients, and log
sensitivity is now stated in api-and-ui.md); `InstanceGuard` check-then-write
(fixed
— guard: `test_guard_loses_cleanly_when_another_starter_wins_the_reclaim`);
`Accept-Ranges` advertised but unimplemented (fixed by the Starlette upgrade —
FileResponse serves real 206/Content-Range, verified live 2026-10-14);
`OSError`→422 mapping (fixed — storage faults now 503; guard:
`test_storage_os_errors_map_to_503_and_path_errors_to_422`); audit
`tail()` reads the whole file (fixed — guards:
`test_tail_reads_a_bounded_window_not_the_whole_file` and
`test_tail_drops_a_line_cut_by_the_window_boundary`); `jobs.db` unbounded
growth (fixed — guard:
`test_job_store_prunes_oldest_finished_jobs_beyond_retention`); CWD-relative
`gsm-analyze` CSV (fixed — guard:
`test_gsm_analyze_default_csv_is_unique_under_paths_reports`);
`current_services()` on the event loop (fixed — guard:
`test_async_enrollment_resolves_services_off_the_event_loop`); `/ready` leaks
exception text (fixed — guard: `test_ready_does_not_leak_exception_text`);
422-vs-404 inconsistency for unknown sources (fixed — guard:
`test_unknown_source_id_is_404_across_routers`).

### 🟢 S2-16 App-core minor batch — FIXED

Benchmark warmup unprotected (fixed — guard:
`test_benchmark_warmup_survives_a_bad_first_row`); `NO_SPEAKER` skips the
checkpoint (fixed — guard:
`test_known_row_without_detected_speaker_still_reports_progress`);
zero-valued duration filters ignored (fixed by later work, re-verified
2026-10-14); `resolve_process_source` ignores disabled sources (fixed —
guard: `test_source_resolution_rejects_disabled_folder_source`).

## Session 1 — scope and environment

- Machine: Windows 11, CPU-only. Both virtual environments carry CPU-only
  PyTorch builds (`.venv` torch 2.14.0+cpu, `.venvgg` torch 2.13.0+cpu) and no
  NVIDIA driver is installed, so **CUDA execution could not be exercised**.
  What was verified instead: the CUDA *refusal* path (explicit `device: cuda`
  against a CPU-only build) on both executors, plus static review of the
  device-resolution code.
- End-to-end harness: real uvicorn server per run, real model weights
  (campplus, redimnet2, emotion2vec_plus_base, faster-whisper-small-tr,
  sherpa-onnx diarization), isolated temp database/index per run, multipart
  uploads exactly as the UI sends them.
- Five runs: `subprocess` executor (emotion off, full parallel machinery),
  `inline` (same sequence, payload comparison), `inline-emotion` (emotion on),
  `timeout` (1s budget), `cuda` (refusal).

## Session 1 — verification summary (what passed)

- **CPU happy path** (subprocess executor, 21/21 checks): enroll → identify
  same-speaker MATCH (hybrid 0.783) → identify different-speaker UNKNOWN
  (0.464) → verify ACCEPT (0.788) → transcribe → diarize (2 speakers on
  concatenated two-speaker audio) → process → embed → repeat identify
  **bit-identical** (determinism on a warm worker).
- **Warm-worker pool**: one worker process pair serves many requests (same
  PID pair across requests; no respawn per request); recycled correctly after
  a hard kill; a replacement serves the next request.
- **Concurrency**: 6 parallel `/v1/process` requests → exactly one 200 and
  five clean 409 `JOB_BUSY` (single-slot job manager), no hangs, no
  response/file cross-contamination.
- **Worker hard-kill mid-request** (both shim and interpreter killed): the
  in-flight request maps to 503 `INFERENCE_CRASH`, the job slot is not
  wedged, and the next request succeeds on a replacement worker.
- **Timeout semantics** (1s budget): 504 `INFERENCE_TIMEOUT`, job slot
  released, the worker is fully terminated (no orphan survives the API's
  `kill()`), and the next request receives **its own** outcome — no stale
  response routing.
- **Graceful shutdown**: server exits on console break without hanging; no
  orphaned inference workers remain (stdin-EOF design works).
- **Cross-executor consistency**: 9 of 10 payload families byte-identical
  between subprocess and inline runs after stripping volatile fields
  (tokens, temp paths, timings). Speaker scores are identical to 17
  significant digits across four runs.
- **CUDA refusal**: inline → 503 `ModelUnavailableError` with the actionable
  "CUDA was selected, but the installed PyTorch runtime cannot use a CUDA
  GPU" message; subprocess → fixed with S1-4 (boot failures now report the
  typed error through the protocol channel).

## Session 1 — findings

### 🔴 S1-1 funasr prints to stdout and corrupts the worker protocol — FIXED

Fixed in the worker-protocol hardening commit: the worker now duplicates the
protocol pipe onto a private handle at startup and reroutes fd 1 to stderr
(`isolate_protocol_channel`), so third-party prints can never interleave with
protocol frames. Regression guard:
`test_protocol_channel_isolation_moves_stray_stdout_writes_to_stderr`.

### 🔴 S1-2 Unmapped domain errors become INFERENCE_CRASH and recycle a healthy worker — FIXED

Fixed in the same commit: `_DOMAIN_ERRORS` is now built by walking
`sa_core.exceptions` for every `SpeakerRecognitionError` subclass, so a new
domain error is mapped automatically; typed attributes (skip code,
index-mismatch reason, diagnostics) survive the round trip. Regression
guards: `test_speaker_not_found_maps_to_domain_error_not_crash` and
`test_domain_error_attributes_survive_the_roundtrip`.

### 🟡 S1-3 STT transcripts are not reproducible across runs — DOCUMENTED

Three runs (subprocess, inline, inline-emotion) of `/v1/transcribe` on the
same audio with the same configuration produced three different transcripts
(different texts, confidences and segment boundaries). The speaker-ID stack
is deterministic by comparison (identical scores across four runs). Cause is
presumably ctranslate2 int8 CPU inference with thread-parallel reductions.
Impact: re-running transcription yields different text; any retry/caching
logic cannot assume stability. Documented in
`docs/engines/speech-to-text.md` (Determinism section): transcripts are not
bit-reproducible, retries/caching must not assume stability, and no thread
pinning knob exists today (a deterministic mode would trade throughput).

### 🟡 S1-4 CUDA-unavailable boot failure presents as INFERENCE_CRASH in subprocess mode — FIXED

With `embedding.device: cuda` on a CPU-only build, the inline executor
surfaces the clean 503 `ModelUnavailableError`; the subprocess executor's
worker died at boot (`create_services` raises before the serve loop), so the
client got 503 `INFERENCE_CRASH` with the traceback tail in `detail`.
Fixed with the S1-1/S1-2 hardening: a worker boot failure now writes its
typed error through the protocol channel before exiting, so the parent maps
it to the real domain error. Regression guard:
`test_worker_boot_failure_reports_domain_error_not_crash`.

### 🟡 S1-5 The headline similarity threshold is dead under the default metric — DOCUMENTED

`identification.similarity_threshold` / `verification.similarity_threshold`
(base.yaml, 0.7) bind only the **cosine** metric (`profile_for` /
`threshold_for` in `src/sa_speaker/config.py:188-228`). The default
`search.metric: hybrid` uses `metric_profiles.hybrid.similarity_threshold`
(0.82, `config.py:166/206`). Observed: identify at hybrid 0.783 returned
`BELOW_THRESHOLD` despite the configured 0.7. An operator tuning the
documented knob sees no effect on the default pipeline.
Documented in `docs/architecture/configuration.md` (Similarity threshold
precedence): the headline knob binds cosine only, other metrics read their
`metric_profiles` entry, and tuning/calibrating a non-cosine pipeline goes
through that metric's profile. Inheriting the generic value into the
per-metric profiles was rejected: it would silently move the hybrid default
from 0.82 to 0.7 and flip live decisions.

### 🟢 S1-6 Windows-only pre-existing unit test failures — FIXED

- `test_new_ui.py::test_serialize_and_ui_sanitizer_handle_path_values`
  expected POSIX path rendering; `str(Path("/srv/…"))` yields backslashes on
  Windows (`serialize` in `src/sa_app/api/serializers.py`). Already fixed by
  the 0.97.3 batch: `serialize` renders `Path` via `as_posix()` and the UI
  sanitizer normalizes `\\` → `/`. Verified by code reading against the
  Windows code path; the assertion cannot distinguish on Linux, and no
  Windows host was available to execute it.
- The two architecture-boundary tests failed locally because stale gitignored
  `src/speaker_recognition/__pycache__` files remain on disk (state git
  cannot represent; a fresh clone passes). Fixed: both tests now require
  Python source — `test_compatibility_package_is_gone` checks for `.py` files
  under the shim and `test_only_the_six_declared_packages_exist` ignores
  top-level directories without source. Regression guard: the tests
  themselves, proven by planting a stale `__pycache__`-only
  `src/speaker_recognition/` (pre-fix: 2 failed; post-fix: 13 passed, and the
  full unit suite was green with the stale directory still in place).

### 🟢 S1-7 Analysis payloads report the server-side temp upload name — FIXED

`/v1/process`, `/v1/emotion` and friends return `file: "tmpXXXX.wav"` (the
`NamedTemporaryFile` name from `temp_upload_file`), not the uploaded
filename, so clients cannot correlate a response with their input by name.
Fixed: the upload endpoints forward the client filename and `run_operation`
reports it for the `process` and `emotion` payloads (inline and subprocess
executors alike). Regression guard:
`test_upload_payloads_report_client_filename_not_temp_name`.

### 🟢 S1-8 faiss AVX2 fallback warning pollutes server logs — FIXED

`ModuleNotFoundError("No module named 'faiss.swigfaiss_avx2'")` is printed
into the API log on CPUs without the AVX2 build. Noise only. Fixed: the
backend's faiss import silences the `faiss.loader` logger while the package
loads, so the fallback chatter stays out of the server log. Regression
guard: `test_faiss_import_silences_loader_chatter`.

### 🟢 S1-9 Worker boot eagerly loads every enabled engine — FIXED

`create_services` constructed emotion + STT + diarization engines at worker
boot even for identify-only traffic: first-request latency ≈ 25s on this
machine (66s including faster-whisper's first inference). The warm pool
mitigated steady-state, but every recycle (config apply, timeout, S1-2's
false crash) paid it again. Fixed in stages: the embedders, Silero VAD, the
Sherpa diarizer and the emotion2vec analyzer already loaded their models on
first use under a lock, and the last eager loaders — the three STT engines
(Faster-Whisper, Wav2Vec2, noisy Whisper) and the Antalia-2 Mini TTS engine —
now do the same: construction is parameters plus device resolution only,
the heavy backend import and the model load happen on the first
transcribe/synthesize, and a missing backend or broken model surfaces the
actionable `ModelUnavailableError` at that point instead of at worker boot.
Regression guards: `test_stt_engines_construct_without_the_backend_and_fail_on_first_use`,
`test_faster_whisper_loads_the_model_once_across_transcriptions`,
`test_engine_constructs_without_the_backend_and_loads_it_once`.

### 🟢 S1-10 Venv launcher doubles the visible worker process count — DOCUMENTED

`.venv\Scripts\python.exe` is a launcher shim that spawns the base
interpreter (`Python312\python.exe`) with an identical command line, so each
logical inference worker appears as two OS processes. Verified that killing
the shim also terminates the interpreter (launcher job object), so the
executor's `kill()` semantics hold. Informational for monitoring/tools.
Recorded in `docs/operations/known-limitations.md` (Architecture and
concurrency) so process-count monitoring knows to count
`api.inference_workers`, not the doubled OS process number.

## Session 1 — coverage analysis and test additions

Unit-suite branch coverage of the parallel-execution modules before this
session: `inference_executor.py` 88.1%, `inference_worker.py` 62.6% (serve
loop only covered by integration tests), `jobs.py` 97.5%,
`persistent_jobs.py` 96.2%, `runtime.py` 66.7% (`run_inference` untested),
`device.py` 89.5%, `faiss_search.py` 75.1% (persist/load error branches).

Critical uncovered blocks that this session's commit adds tests for:

- unmapped domain-error wrapping (S1-2 regression guard),
- dead-worker recycling and the kept-dying retry loop,
- pre-request crash and exit/signal descriptions,
- the worker's real protocol: empty/whitespace lines, malformed JSON,
  single-sample audio, EOF shutdown, warm reuse;
- `run_inference` job-slot semantics, `execute_request` inline dispatch,
  `with_playback`;
- JobHandle control calls on terminal states, empty-`current` updates;
- `JobStore.get` for unknown ids;
- `cuda_is_available` without torch;
- `ServiceState` failure recovery and close-with-active-lease.

## Session 1 Verification Re-Check (0.97.1) — findings

### 🔴 S1-R1 `_windows_process_alive` incorrectly invokes `ctypes.windll.OpenProcess` — FIXED

`src/sa_app/api/instance_guard.py:53-56` sets `kernel32 = getattr(ctypes, "windll", None)`
and calls `kernel32.OpenProcess(...)`. Because `ctypes.windll` is a `LibraryLoader`
and not the `kernel32` DLL handle, attribute access attempts to load `OpenProcess.dll`,
raising `AttributeError: OpenProcess` / `FileNotFoundError`. This breaks `InstanceGuard`
and `JobStore.fail_orphans` on Windows.
Fixed by accessing `ctypes.windll.kernel32.OpenProcess`.

### 🟡 S1-R2 Neural embedders crash on single-sample / undersized audio inputs — FIXED

Direct calls to `CampPlusEmbedder.embed()`, `RedimNet2Embedder.embed()`, or
`EcapaEmbedder.embed()` with audio shorter than feature extraction window sizes
(< 400 samples / 25ms) crash with unhandled `AssertionError` in Kaldi fbank or
`RuntimeError` (padding size exceeding dimension in torch `F.pad`).
Fixed by adding `< 400` sample duration validation raising `InvalidAudioError`.

### 🟡 S1-R3 `SubprocessExecutor._warm_run` does not reset `_pool` on timeout — FIXED

In `src/sa_app/api/inference_executor.py:260-265`, `worker.run()` catches `queue.Empty`,
terminates the worker with `self.kill()`, and raises `InferenceTimeoutError`.
However, `_warm_run` only catches `InferenceCrashError` to execute `_pool = None`.
Fixed by clearing `self._pool = None` on `InferenceTimeoutError`.

### 🟡 S1-R4 Precision divergence between CUDA (fp16) and CPU (fp32) in STT — DOCUMENTED

`NoisyWhisperTurkishEngine` in `src/sa_stt/engines.py:124` hardcodes
`torch_dtype=torch.float16 if device == "cuda" else torch.float32`. This produces
numerical discrepancies in model outputs between GPU and CPU runs.
Documented precision difference; configurable device dtype. The dtype split is
the standard per-device choice (fp16 on CUDA, fp32 on CPU) and the divergence
is inherent to differing hardware, matching S1-3's documented
non-reproducibility; a dtype knob stays out until an operator needs it.

### 🟢 S1-R5 `JobHandle.snapshot()` calculates unclamped `percent` when `done > total` — FIXED

In `src/sa_app/api/jobs.py:218`, `percent` is computed as `round(100.0 * self.done / self.total, 1)`
without capping by `min(self.done, self.total)`, resulting in percentages exceeding 100% (e.g. 150%).
Fixed by using clamped `effective_done = min(self.done, self.total)`.

## Session 2 Bug Scan Fixes (0.97.3)

All critical, medium, and low issues identified during the repository-wide static analysis scan have been fixed and verified:

### 🔴 Critical Fixes
- **C-1:** `InstanceGuard._windows_process_alive` fixed to call `ctypes.windll.kernel32.OpenProcess`.
- **C-2:** Open redirect bypass (`set_locale` in `ui.py`) fixed to reject schemes, netlocs, and backslash paths.
- **C-3:** CSV formula injection (`export_job_csv` in `ui.py`) sanitized by prefixing dangerous formula triggers (`=`, `+`, `-`, `@`, `\t`, `\r`) with a single quote.
- **C-4:** Undersized audio crash in neural embedders guarded with 400-sample check in `CampPlusEmbedder`, `RedimNet2Embedder`, and `EcapaEmbedder`.

### 🟡 Medium Fixes
- **M-1:** Job control TOCTOU race in `jobs.py` resolved by passing `job_id` atomically into `pause`, `resume`, and `stop`.
- **M-2:** `SubprocessExecutor._warm_run` cleans up `_pool` on `InferenceTimeoutError`.
- **M-3:** File hash computation in `enrollment/service.py` converted to 64KB chunked stream hashing.
- **M-4:** Glob path traversal risk in `_reference_audio_recording` replaced with direct folder `iterdir()` match.
- **M-5:** Unchecked boolean parsing in `apply_admin_settings` for `allow_local_file_dialog` fixed.
- **M-6:** Intermediate SSE progress events in `app.js` now update live DOM elements before completion.
- **M-7:** Missing model key lookup in `apply_benchmark_overrides` now safely catches `KeyError`.

### 🟢 Low Fixes
- **L-1:** SQLite connection in `database.py` safely closed on schema `OperationalError`.
- **L-2:** Rate limit window dictionary in `rate_limit.py` refreshes LRU eviction order on existing hits.
- **L-3:** Query parameters in UI redirects properly URL-encoded using `quote_plus`.
- **L-4:** HTTP Bearer token parsing in `auth.py` accepts case-insensitive scheme prefix.
- **L-5:** Benchmark filters in `benchmark_sampling.py` check `val is not None` before numeric filtering.
- **L-6:** `JobHandle.snapshot()` clamps percentage to $[0.0, 100.0]\%$.


