
# Session 2: Repository-Wide Bug & Security Scan Report

**Scan Environment & Scope:**
- Repository Root: `c:/Users/topas/Desktop/voiceProject`
- Base Commit: `3e2ef68` (Version: `0.97.2`, Branch: `dev`)
- Packages Audited: `sa_core`, `sa_stt`, `sa_emotion`, `sa_speaker`, `sa_app` (FastAPI host, worker IPC, UI routers, templates, static JS)
- Status: **Read-Only Audit** — no production code modified.

---

## 1. Executive Summary

| Category | 🔴 Critical | 🟡 Medium | 🟢 Low | Total |
| :--- | :---: | :---: | :---: | :---: |
| **Static Analysis & Runtime Crash Risks** | 2 | 2 | 3 | 7 |
| **Concurrency, IPC & Memory Management** | 0 | 3 | 1 | 4 |
| **Security, Traversal & Input Validation** | 2 | 2 | 2 | 6 |
| **Total Findings** | **4** | **7** | **6** | **17** |

---

## 2. Categorized Findings by Severity

### 🔴 Critical (Crash / Security Vulnerability / Data Loss)

#### 🔴 C-1. Windows Process Check Crashes with `AttributeError` / `FileNotFoundError`
- **Location:** [`src/sa_app/api/instance_guard.py:53-56`](/src/sa_app/api/instance_guard.py#L53-L56)
- **Root Cause:**
  ```python
  kernel32 = getattr(ctypes, "windll", None)
  handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
  ```
  `ctypes.windll` is a `LibraryLoader` instance, not a DLL handle. Accessing `kernel32.OpenProcess` instructs ctypes to load a DLL named `OpenProcess.dll`, throwing `AttributeError: OpenProcess` / `FileNotFoundError`.
- **Impact:** Crashes `InstanceGuard.acquire()` and `JobStore.fail_orphans()` on all Windows hosts at boot or recovery time whenever checking whether a previously recorded PID is alive.
- **Suggested Fix:**
  ```python
  windll = getattr(ctypes, "windll", None)
  if windll is None or not hasattr(windll, "kernel32"):
      return False
  handle = windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
  ```

---

#### 🔴 C-2. Open Redirect Bypass via Leading Backslash in `set_locale`
- **Location:** [`src/sa_app/api/routers/ui.py:3540-3542`](/src/sa_app/api/routers/ui.py#L3540-L3542)
- **Root Cause:**
  ```python
  if not target.startswith("/") or target.startswith("//"):
      target = "/ui/workspace"
  ```
  The guard only blocks targets beginning with `//`. It fails to guard against `/\` or `/\\`.
- **Impact:** A URL like `GET /ui/lang/en?next=/\attacker.com` bypasses the check. Modern browsers (Chromium, WebKit, Firefox) normalize `/\attacker.com` to `//attacker.com`, redirecting users to an off-site phishing domain upon changing language.
- **Suggested Fix:**
  ```python
  from urllib.parse import urlsplit

  parsed = urlsplit(target)
  if (
      not target.startswith("/")
      or target.startswith("//")
      or target.startswith("/\\")
      or parsed.netloc
  ):
      target = "/ui/workspace"
  ```

---

#### 🔴 C-3. CSV Formula Injection (CWE-1236) in Job Export
- **Location:** [`src/sa_app/api/routers/ui.py:3379-3405`](/src/sa_app/api/routers/ui.py#L3379-L3405)
- **Root Cause:**
  The `export_job_csv` endpoint writes unescaped strings directly to the CSV output stream:
  ```python
  writer.writerow([speaker.get("speakerLabel", ""), speaker.get("identity") or "", ...])
  ```
- **Impact:** Speaker labels or identities derived from audio filenames or user uploads containing formula triggering prefixes (`=`, `+`, `-`, `@`, `\t`, `\r`) will execute arbitrary spreadsheet macros or command line executions when opened in Microsoft Excel or LibreOffice Calc.
- **Suggested Fix:** Sanitize cell strings by prepending an apostrophe `'` if the stripped value begins with `=`, `+`, `-`, `@`, `\t`, or `\r`.

---

#### 🔴 C-4. Unhandled Crash on Undersized Audio in Neural Embedders
- **Location:**
  - [`src/sa_speaker/embedding/campplus.py:87`](/src/sa_speaker/embedding/campplus.py#L87)
  - [`src/sa_speaker/embedding/redimnet2.py:68`](/src/sa_speaker/embedding/redimnet2.py#L68)
  - [`src/sa_speaker/embedding/ecapa.py:88`](/src/sa_speaker/embedding/ecapa.py#L88)
- **Root Cause:** When audio shorter than the minimum feature extraction window ($< 400$ samples / $25\text{ ms}$ at $16\text{ kHz}$) is passed directly to the embedder (e.g. via `/v1/embed` or when `min_segment_seconds` is configured low), Kaldi fbank feature extraction throws an unhandled `AssertionError`, and PyTorch `F.pad` raises a fatal `RuntimeError: Padding size should be less than the corresponding input dimension`.
- **Impact:** Fatal unhandled crash of inference processes on single-sample, zero-length, or truncated audio segments.
- **Suggested Fix:** Enforce a minimum length check ($N \ge 400$ samples) in `embed()` methods before calling feature extractors; raise `InvalidAudioError("Audio duration is too short for embedding extraction")` or pad with zeros if within tolerance.

---

### 🟡 Medium (Wrong Results / Denial of Service / Concurrency Races)

#### 🟡 M-1. Job Control TOCTOU Race Condition in `POST /ui/jobs/{job_id}/{action}`
- **Location:** [`src/sa_app/api/routers/ui.py:3457-3462`](/src/sa_app/api/routers/ui.py#L3457-L3462) & [`src/sa_app/api/routers/analysis.py:350-359`](/src/sa_app/api/routers/analysis.py#L350-L359)
- **Root Cause:**
  ```python
  active = manager.snapshot()
  if active is None or active.get("jobId") != job_id:
      raise HTTPException(status_code=409, detail="Job is not active")
  getattr(manager, action)()  # manager.stop() takes no job_id parameter!
  ```
- **Impact:** If Job 1 finishes and Job 2 starts immediately in the narrow window between `manager.snapshot()` and `manager.stop()`, a stop request intended for Job 1 cancels Job 2. Furthermore, `POST /v1/jobs/stop` does not accept a `job_id` at all.
- **Suggested Fix:** Pass `expected_job_id: str | None = None` into `manager.stop()`, `manager.pause()`, and `manager.resume()`, asserting the active job matches inside `manager._lock`.

---

#### 🟡 M-2. Unreaped Warm Worker on `InferenceTimeoutError`
- **Location:** [`src/sa_app/api/inference_executor.py:260-265, 340-346`](/src/sa_app/api/inference_executor.py#L260-L265)
- **Root Cause:** In `_warm_run`, only `InferenceCrashError` is caught to clear `_pool`:
  ```python
  except InferenceCrashError:
      with _pool_lock:
          if _pool is worker:
              _pool.shutdown()
              _pool = None
  ```
  `InferenceTimeoutError` terminates the child via `self.kill()` inside `worker.run()`, but bypasses the `except InferenceCrashError:` block in `_warm_run`.
- **Impact:** The killed worker remains in `_pool` until the next request arrives and checks `_pool.alive`. In the meantime, lingering stderr drain threads and defunct subprocess references are not cleanly reaped.
- **Suggested Fix:** Catch `(InferenceCrashError, InferenceTimeoutError)` in `_warm_run` to ensure `_pool` is cleared immediately upon timeout.

---

#### 🟡 M-3. Unbounded Memory Allocation Hashing Large Audio in Enrollment
- **Location:** [`src/sa_speaker/enrollment/service.py:520, 801`](/src/sa_speaker/enrollment/service.py#L520)
- **Root Cause:**
  ```python
  audio_hash = sha256(source.read_bytes()).hexdigest()
  ```
  `source.read_bytes()` reads the entire file into a contiguous memory block in RAM.
- **Impact:** Large batch enrollment jobs or high-definition multi-channel WAV recordings cause large memory spikes, contributing to memory exhaustion and potential OOM kills.
- **Suggested Fix:** Stream file contents in 64 KB chunks:
  ```python
  hasher = sha256()
  with source.open("rb") as f:
      while chunk := f.read(65536):
          hasher.update(chunk)
  audio_hash = hasher.hexdigest()
  ```

---

#### 🟡 M-4. Glob Metacharacter Injection in Retained Reference Audio Resolution
- **Location:** [`src/sa_app/api/routers/ui.py:2591`](/src/sa_app/api/routers/ui.py#L2591)
- **Root Cause:**
  ```python
  matches = [item for item in folder.glob(f"*/{filename}") if item.is_file()]
  ```
- **Impact:** If `filename` contains glob wildcards (`*`, `?`, `[`), `Path.glob` performs wildcard pattern matching across speaker subdirectories rather than matching literal filenames.
- **Suggested Fix:** Use `glob.escape(filename)` or direct subdirectory iteration:
  ```python
  matches = [
      sub / filename for sub in folder.iterdir() if sub.is_dir() and (sub / filename).is_file()
  ]
  ```

---

#### 🟡 M-5. `allow_local_file_dialog` Cannot Be Disabled from Admin Settings Form
- **Location:** [`src/sa_app/api/routers/ui.py:2827-2830`](/src/sa_app/api/routers/ui.py#L2827-L2830) & [`admin_settings_form.html:27`](/src/sa_app/ui/templates/partials/admin_settings_form.html#L27)
- **Root Cause:**
  ```python
  if "allow_local_file_dialog" in form:
      candidate.api.allow_local_file_dialog = str(
          form.get("allow_local_file_dialog", "")
      ).lower() in {"1", "true", "yes", "on"}
  ```
  HTML checkboxes are omitted from form submissions when unchecked.
- **Impact:** Once enabled, the operator can never disable `allow_local_file_dialog` through the web UI; unchecking the box simply leaves the setting untouched.
- **Suggested Fix:** When submitting the admin settings form, treat the absence of `"allow_local_file_dialog"` as `False` (or include a hidden input fallback).

---

#### 🟡 M-6. Live Job Card Discards Progress Updates Over SSE
- **Location:** [`src/sa_app/ui/static/app.js:496-503`](/src/sa_app/ui/static/app.js#L496-L503)
- **Root Cause:**
  ```javascript
  source.addEventListener("job", (event) => {
    let job = JSON.parse(event.data || "null");
    if (!job || !TERMINAL_STATES.has(job.state)) return;
    source.close();
    ...
  });
  ```
- **Impact:** Non-terminal progress events are discarded. The user interface remains frozen at 0% or its initial render state during long jobs. Ironically, if SSE disconnects, the polling fallback renders live progress correctly.
- **Suggested Fix:** Update the DOM progress bar and status text (`card.querySelector(".progress-bar")?.style.setProperty("width", `${job.percent}%`)`) upon receiving intermediate job events.

---

#### 🟡 M-7. Unhandled `KeyError` in Benchmark Metric Overrides Leading to HTTP 500
- **Location:** [`src/sa_app/application/benchmark_config.py:19-36`](/src/sa_app/application/benchmark_config.py#L19-L36)
- **Root Cause:**
  ```python
  if "metric" in options:
      candidate.search.metric = options["metric"]
  if "similarityThreshold" in options:
      profile = candidate.identification.profile_for(candidate.search.metric)
  ```
  `profile_for` raises `KeyError` if `metric` is not in `metric_profiles`. The exception handler only catches `(TypeError, ValueError, ValidationError)`.
- **Impact:** An invalid metric name passed to `POST /v1/benchmark/run` triggers an unhandled HTTP 500, leaving the created background job in an un-finalized state.
- **Suggested Fix:** Catch `KeyError` in the exception block and map it to `ValueError(f"Unknown metric '{options['metric']}'")`.

---

### 🟢 Low (Robustness / Style / Resource Cleanup)

#### 🟢 L-1. SQLite Connection Leak on `OperationalError`
- **Location:** [`src/sa_speaker/persistence/database.py:147-152`](/src/sa_speaker/persistence/database.py#L147-L152)
- **Root Cause:** `Database.__init__` catches `sqlite3.DatabaseError` and closes `connection`, but explicitly re-raises `sqlite3.OperationalError` without closing it.
- **Suggested Fix:** Close `connection` in a `finally` block if initialization does not succeed.

---

#### 🟢 L-2. Rate Limiter LRU Eviction Resets Limited Clients' Window
- **Location:** [`src/sa_app/api/rate_limit.py:37-47`](/src/sa_app/api/rate_limit.py#L37-L47)
- **Root Cause:** When `len(timestamps) >= limit`, the client's entry in `_windows` is not refreshed to the end of the dictionary. When new clients arrive, the rate-limited client is popped first, resetting their rate-limit quota.
- **Suggested Fix:** Move the client key to the end of `_windows` even when rate limiting is triggered.

---

#### 🟢 L-3. Unencoded URL Query Parameters in UI Redirects
- **Location:** [`src/sa_app/api/routers/ui.py:2789, 3198, 3470`](/src/sa_app/api/routers/ui.py#L2789)
- **Root Cause:**
  ```python
  RedirectResponse(f"/ui/catalog?includeInactive=1&speaker={speaker_id}")
  ```
  `speaker_id`, `source_id`, and `job_id` are interpolated without URL encoding.
- **Impact:** Speaker IDs containing `&`, `?`, `#`, or whitespace produce corrupted query strings.
- **Suggested Fix:** Use `urllib.parse.quote_plus(speaker_id)`.

---

#### 🟢 L-4. Case-Sensitive `Bearer ` Authorization Prefix
- **Location:** [`src/sa_app/api/auth.py:42`](/src/sa_app/api/auth.py#L42)
- **Root Cause:** `header.removeprefix("Bearer ").strip()` fails on lowercase `bearer ` or `BEARER `.
- **Suggested Fix:** Use regex or case-insensitive matching: `re.sub(r"(?i)^bearer\s+", "", header).strip()`.

---

#### 🟢 L-5. Information Disclosure in Unauthenticated `/ready` Endpoint
- **Location:** [`src/sa_app/api/routers/system.py:156-160`](/src/sa_app/api/routers/system.py#L156-L160)
- **Root Cause:** `detail: str(exc)` is returned to unauthenticated callers when readiness probes encounter an error.
- **Suggested Fix:** Log the internal exception and return a sanitized generic error message (e.g. `{"status": "not_ready", "detail": "Runtime initialization failed"}`).

---

#### 🟢 L-6. Truthiness Check Ignores Zero-Valued Benchmark Duration Filters
- **Location:** [`src/sa_app/application/benchmark_sampling.py:67-72`](/src/sa_app/application/benchmark_sampling.py#L67-L72)
- **Root Cause:** `if min_duration_seconds:` evaluates to `False` when `min_duration_seconds == 0.0`.
- **Suggested Fix:** Check `if min_duration_seconds is not None:`.

---

## 3. Recommended Remediation Plan

Following the project's commit rules (one logical change and version bump per commit), fixes should be grouped and landed in order:

1. **Commit 1 (`fix`): Core Crashes & Security Vulnerabilities**
   - Fix `InstanceGuard` Windows `ctypes.windll.kernel32.OpenProcess` (C-1)
   - Fix Open Redirect in `set_locale` (C-2)
   - Sanitize CSV formula prefixes in job export (C-3)
   - Add minimum length guard in embedders (C-4)
2. **Commit 2 (`fix`): Concurrency, Control & Worker Lifecycle**
   - Add atomic job matching to job control actions (M-1)
   - Clean up `_pool` on `InferenceTimeoutError` (M-2)
   - Stream hash calculation in batch enrollment (M-3)
   - Escape glob patterns in reference audio resolution (M-4)
3. **Commit 3 (`fix`): UI Responsiveness & Edge Cases**
   - Fix `allow_local_file_dialog` form handling (M-5)
   - Add live progress DOM updates to SSE in `app.js` (M-6)
   - Catch `KeyError` in benchmark config (M-7)
   - Fix SQLite connection leak, URL escaping, and auth header prefix (L-1 to L-6)

---

Session 2 scan is complete with zero changes applied to the working tree. Ready to proceed to **Session 3 (Optimization, Bottlenecks & Pipeline Design)** or implement fixes per your instruction.