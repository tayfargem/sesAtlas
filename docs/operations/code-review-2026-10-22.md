# Code Review and Bug Scan — 2026-10-22 (Version 0.126.7)

Comprehensive, fine-grained code review across all application layers (`sa_core`, `sa_speaker`, `sa_emotion`, `sa_stt`, `sa_tts`, `sa_app`, and tests). Every finding below was verified directly against the disk source.

---

## Findings Summary

| # | Severity | Category | Location | Summary |
|---|---|---|---|---|
| 1 | 🔴 High | Math / Robustness | `src/sa_speaker/matching.py:273-278` | Potential `OverflowError: math range error` in `calibrate_score` on unclipped exponent argument. |
| 2 | 🟡 Moderate | Concurrency | `src/sa_speaker/speaker_engine.py:141-150` | Unsynchronized dictionary access and duplicate computation in `_StageCache.segments`. |
| 3 | 🟡 Moderate | Performance / Concurrency | `src/sa_app/api/inference_executor.py:462` | Blocking `spawn()` call under global `_pool_lock` starves worker checkout/release across threads. |
| 4 | 🟡 Moderate | Reliability / IPC | `src/sa_app/api/inference_executor.py:338` | `json.loads` in `_WarmWorker.run` does not retire child on malformed JSON, poisoning subsequent requests. |
| 5 | 🟡 Moderate | Data Integrity / Job Store | `src/sa_app/api/runtime.py:72` & `src/sa_app/api/routers/enrollment.py:353-371` | Failed inference and enrollment jobs incorrectly marked as `completed` due to missing `handle.fail()`. Also `handle` omitted in `enroll_recording`. |
| 6 | 🟢 Low | Logic / Dead Code | `src/sa_core/media/download.py:136-141` | Unreachable dead code checking `info.get("_type") == "playlist"` after previous line already handled it. |
| 7 | 🟢 Low | Error Message / UX | `src/sa_core/vad/firered_vad.py:100` | Misleading sample rate error message: `"requires {audio.sample_rate} Hz audio at {_REQUIRED_SAMPLE_RATE} Hz"`. |
| 8 | 🟢 Low | Consistency / UX | `src/sa_core/vad/placeholders.py:42` | Stale error hint omits `'ten'` from working VAD backends list. |
| 9 | 🟢 Low | Performance | `src/sa_core/vad/ten_vad.py:128-139` | VAD retry ladder re-runs native ONNX inference across all audio frames instead of reusing probabilities. |
| 10 | 🔴 High | Quality Gate / Suite | `tests/unit/test_coverage_completeness.py:50-70` | Coverage guard fails on stale `coverage.json` and checks non-existent/deleted source files. |

---

## Detailed Findings and Fix Directions

### 1. `calibrate_score` Math Overflow (`src/sa_speaker/matching.py:273-278`)
- **Root Cause**: `calibrate_score` calculates `1.0 / (1.0 + exp(-(config.sigmoid_a * score + config.sigmoid_b)))`. In standard Python `math.exp(z)`, if $z > 709.78$, Python raises `OverflowError: math range error`.
- **Impact**: Any outlier score or aggressively scaled sigmoid calibration parameter immediately crashes identification / verification calls with an uncaught `OverflowError`.
- **Fix Direction**: Bound the exponent argument: if $z > 700.0$, return `0.0`; if $z < -700.0$, return `1.0`; otherwise evaluate `1.0 / (1.0 + exp(z))`.

### 2. `_StageCache.segments` Unsynchronized Mutation (`src/sa_speaker/speaker_engine.py:141-150`)
- **Root Cause**: `_StageCache.load()` acquires `self._lock`, but `_StageCache.segments()` reads and mutates `entry.segments[subkey]` with no lock.
- **Impact**: Under concurrent multi-threaded API requests for the same audio file, multiple threads race on dictionary access, risking `RuntimeError: dictionary changed size during iteration` and redundant duplicate diarization/VAD runs.
- **Fix Direction**: Protect read and write of `entry.segments` with `self._lock` (using double-checked locking around `builder()`).

### 3. Worker Spawn Under Global Pool Lock (`src/sa_app/api/inference_executor.py:462`)
- **Root Cause**: `_WorkerPool.acquire` runs `worker = self._free.pop() if self._free else spawn()` inside `with _pool_lock:`. `spawn()` constructs a `_WarmWorker`, writing JSON config to disk, creating temporary files, and calling `subprocess.Popen(...)`.
- **Impact**: `subprocess.Popen` takes up to several hundred milliseconds on Windows. Holding `_pool_lock` starves all other requests trying to release or check out workers during spawn.
- **Fix Direction**: Under `_pool_lock`, pop a free worker or set a flag. Perform `spawn()` outside `_pool_lock`.

### 4. Malformed JSON Line Worker Desynchronization (`src/sa_app/api/inference_executor.py:338`)
- **Root Cause**: `_WarmWorker.run` calls `outcome = json.loads(response)`. If `response` contains invalid JSON, `json.loads` raises `JSONDecodeError`. The worker is neither marked retired nor killed.
- **Impact**: The worker is returned to `self._free` in `pool.release(worker)`. The next request receives the desynchronized worker pipe and fails or receives corrupted responses.
- **Fix Direction**: Catch `json.JSONDecodeError`, call `self._retired = True`, `self.kill()`, and raise `InferenceCrashError`.

### 5. False "Completed" State on Failed Jobs (`src/sa_app/api/runtime.py:72` & `src/sa_app/api/routers/enrollment.py:353-371`)
- **Root Cause**: In `run_inference` and `enroll_recording_endpoint`, exceptions from `execute_request` were not caught to call `handle.fail(str(exc))`. When the function unwinds to `finally: job_manager.finish(handle.job_id)`, `handle.error` is `None`, so `handle.complete()` sets `state="completed"`. Furthermore, in `enroll_recording_endpoint`, `handle` was not forwarded to `execute_request`.
- **Impact**: Failed inference and enrollment jobs appear as successful/completed in `jobs.db` and the UI. Saturated pool queueing and cancellation are not tracked.
- **Fix Direction**: Add `except Exception as exc: handle.fail(str(exc)); raise`. Forward `handle=handle` in `enroll_recording_endpoint`.

### 6. Unreachable Dead Code in URL Download (`src/sa_core/media/download.py:136-141`)
- **Root Cause**: Line 132 checks `if extractor in REJECTED_EXTRACTORS or info.get("_type") == "playlist": raise DownloadRejectedError(...)`. Then line 136 checks `if info.get("_type") == "playlist":`, which is impossible to reach.
- **Impact**: Dead code. The intention was to check for collection entries or `_type == "multi_video"`.
- **Fix Direction**: Check `if "entries" in info or info.get("_type") == "multi_video":`.

### 7. Misleading Error Message in FireRedVAD (`src/sa_core/vad/firered_vad.py:100`)
- **Root Cause**: String template reads: `f"FireRedVAD requires {audio.sample_rate} Hz audio at {_REQUIRED_SAMPLE_RATE} Hz; set audio.target_sample_rate to {_REQUIRED_SAMPLE_RATE}."`
- **Impact**: Misleading error text like `"FireRedVAD requires 8000 Hz audio at 16000 Hz"`.
- **Fix Direction**: Change to `f"FireRedVAD requires {_REQUIRED_SAMPLE_RATE} Hz audio but received {audio.sample_rate} Hz; set audio.target_sample_rate to {_REQUIRED_SAMPLE_RATE}."`

### 8. Incomplete VAD Backend List in Placeholders (`src/sa_core/vad/placeholders.py:42`)
- **Root Cause**: Placeholder hint says: `"Select 'firered' or 'silero' for a working backend."`
- **Impact**: Omits `'ten'`, which was added as an official working backend in 0.120.0.
- **Fix Direction**: Change to `"Select 'firered', 'silero' or 'ten' for a working backend."`

### 9. Redundant ONNX Frame Invocations on VAD Retries (`src/sa_core/vad/ten_vad.py:128-139`)
- **Root Cause**: `TenVadVoiceActivityDetector._segments` computes frame flags by running `vad.process(frame)` on all frames. During robustness retry with lower thresholds, it runs the entire ONNX model across all frames again for each threshold candidate.
- **Impact**: 2x to 5x latency overhead for quiet audio.
- **Fix Direction**: Compute frame probabilities once; threshold with `probabilities >= threshold` on each retry attempt.

### 10. Coverage Completeness Guard Failure and Stale Coverage Report (`tests/unit/test_coverage_completeness.py`)
- **Root Cause**: `coverage.json` was not regenerated after recent code extractions. `test_every_measured_source_module_has_a_covered_line` iterated through `coverage.json` entries without checking if the module still exists in `_source_files()`, failing on deleted `src/sa_stt/types.py`.
- **Impact**: Unit test suite fails on `test_coverage_completeness.py`.
- **Fix Direction**: In `test_every_measured_source_module_has_a_covered_line`, filter for `name in source_files`. Regenerate `coverage.json`, `docs/operations/COVERAGE.md`, `htmlcov`, and `coverage.xml`.
