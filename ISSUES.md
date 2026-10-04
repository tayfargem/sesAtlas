# SesAtlas issue log

Cross-session log maintained by the review plan: every verification or scan
session appends its findings here, ranked by severity. No entry is removed
until its fix lands in a reviewable commit. Documentation-vs-implementation
conflicts live separately in `docs/plans/issues.md`.

- **Session 1** (2026-10-04, verified commit `5d24a19`, version 0.91.2):
  parallel-execution verification and test coverage.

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
  GPU" message; subprocess → see S1-4.

## Session 1 — findings

### 🔴 S1-1 funasr prints to stdout and corrupts the worker protocol

With the default configuration (`emotion.enabled: true`), the first emotion
analysis makes `funasr` (emotion2vec stack) write notice lines to the
worker child's **stdout** — the same pipe that carries the newline-JSON
request/response protocol:

```
Notice: ffmpeg is not installed. torchaudio is used to load audio
If you want to use ffmpeg backend to load audio, please install it by:
	sudo apt install ffmpeg # ubuntu
	# brew install ffmpeg # mac
funasr version: 1.4.16.
```

Source: funasr 1.4.16 (`funasr/utils/load_utils.py` ffmpeg probe and module
import side effects), reached via `sa_emotion/emotion2vec.py` (`from funasr
import AutoModel` at first `predict`).

Consequences, all reproduced end-to-end:

1. The parent (`src/sa_app/api/inference_executor.py`, `_WarmWorker.run`)
   pops a junk line instead of the JSON response → `json.loads` fails →
   the request fails with 422 `ValueError: Expecting value: line 1 column 1`.
2. The worker's real response stays queued, so **subsequent requests pop
   stale lines**: every later operation fails with parse errors, and a
   request can be answered with the *previous* request's payload — a
   silent wrong-data path (data integrity).
3. The corruption persists for the worker's lifetime (no recovery).

The inline executor is unaffected (funasr prints land in the server log, no
protocol pipe) — the emotion path passes 12/12 inline and breaks in
subprocess mode.

**Suggested fix direction:** isolate the protocol channel — at worker start,
redirect the process's real stdout (fd 1) to stderr and serve the newline-JSON
protocol on a dedicated pipe/handle, so third-party library prints can never
interleave with protocol frames.

### 🔴 S1-2 Unmapped domain errors become INFERENCE_CRASH and recycle a healthy worker

`_DOMAIN_ERRORS` in `src/sa_app/api/inference_executor.py` (lines 92-104)
omits `SpeakerNotFoundError`, `SearchIndexMismatchError`,
`EmbeddingDimensionMismatchError`, `AudioSkippedError`,
`EnrollmentValidationError` and the `SpeakerRecognitionError` base. When the
worker reports one of these, `_raise_domain_error` (lines 146-157) wraps it
as `InferenceCrashError`:

1. **Cross-executor divergence** (reproduced both ways):
   `POST /v1/verify` with an unknown speaker returns **404
   `SpeakerNotFoundError`** through the inline executor but **503
   `INFERENCE_CRASH`** through the subprocess executor.
2. **Healthy worker killed**: `_warm_run`'s crash handler (lines 336-344)
   shuts the worker down, so the next request pays a full model reload —
   observed 66.7s for the request following the 503 versus 0.5s warm.

**Suggested fix direction:** map every `SpeakerRecognitionError` subclass by
name (or reconstruct by walking `sa_core.exceptions`) and reserve worker
recycling for actual process death.

### 🟡 S1-3 STT transcripts are not reproducible across runs

Three runs (subprocess, inline, inline-emotion) of `/v1/transcribe` on the
same audio with the same configuration produced three different transcripts
(different texts, confidences and segment boundaries). The speaker-ID stack
is deterministic by comparison (identical scores across four runs). Cause is
presumably ctranslate2 int8 CPU inference with thread-parallel reductions.
Impact: re-running transcription yields different text; any retry/caching
logic cannot assume stability.

**Suggested fix direction:** pin `intra_threads` for the ctranslate2 engine
(and verify), or document the nondeterminism.

### 🟡 S1-4 CUDA-unavailable boot failure presents as INFERENCE_CRASH in subprocess mode

With `embedding.device: cuda` on a CPU-only build, the inline executor
surfaces the clean 503 `ModelUnavailableError`; the subprocess executor's
worker dies at boot (`create_services` raises before the serve loop), so the
client gets 503 `INFERENCE_CRASH` with the traceback tail in `detail`.
Root cause is the same mapping gap as S1-2 (boot-time domain error reported
as a crash).

### 🟡 S1-5 The headline similarity threshold is dead under the default metric

`identification.similarity_threshold` / `verification.similarity_threshold`
(base.yaml, 0.7) bind only the **cosine** metric (`profile_for` /
`threshold_for` in `src/sa_speaker/config.py:188-228`). The default
`search.metric: hybrid` uses `metric_profiles.hybrid.similarity_threshold`
(0.82, `config.py:166/206`). Observed: identify at hybrid 0.783 returned
`BELOW_THRESHOLD` despite the configured 0.7. An operator tuning the
documented knob sees no effect on the default pipeline.

**Suggested fix direction:** either let the per-metric profiles inherit the
generic value unless explicitly overridden, or state the precedence in
`docs/architecture/configuration.md`.

### 🟢 S1-6 Windows-only pre-existing unit test failures

- `test_new_ui.py::test_serialize_and_ui_sanitizer_handle_path_values`
  expects POSIX path rendering; `str(Path("/srv/…"))` yields backslashes on
  Windows (`serialize` in `src/sa_app/api/serializers.py`).
- The two architecture-boundary tests fail locally because stale gitignored
  `src/speaker_recognition/__pycache__` files remain on disk (state git
  cannot represent; a fresh clone passes).

### 🟢 S1-7 Analysis payloads report the server-side temp upload name

`/v1/process`, `/v1/emotion` and friends return `file: "tmpXXXX.wav"` (the
`NamedTemporaryFile` name from `temp_upload_file`), not the uploaded
filename, so clients cannot correlate a response with their input by name.

### 🟢 S1-8 faiss AVX2 fallback warning pollutes server logs

`ModuleNotFoundError("No module named 'faiss.swigfaiss_avx2'")` is printed
into the API log on CPUs without the AVX2 build. Noise only.

### 🟢 S1-9 Worker boot eagerly loads every enabled engine

`create_services` constructs emotion + STT + diarization engines at worker
boot even for identify-only traffic: first-request latency ≈ 25s on this
machine (66s including faster-whisper's first inference). The warm pool
mitigates steady-state, but every recycle (config apply, timeout, S1-2's
false crash) pays it again. Optimization material for Session 3.

### 🟢 S1-10 Venv launcher doubles the visible worker process count

`.venv\Scripts\python.exe` is a launcher shim that spawns the base
interpreter (`Python312\python.exe`) with an identical command line, so each
logical inference worker appears as two OS processes. Verified that killing
the shim also terminates the interpreter (launcher job object), so the
executor's `kill()` semantics hold. Informational for monitoring/tools.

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
