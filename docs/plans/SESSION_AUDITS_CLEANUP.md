# Session Audit Reports — Verification Record

**Verified:** 2026-10-16, at commit `0355ad5` (version 0.103.2, branch `dev`)  
**Scope:** every finding from the three session reports below was re-checked against the
current source before any change was planned.

## Outcome

**All findings from Sessions 1, 2 and 3 are fixed (or documented, where the report itself
chose documentation) and committed. Nothing was missed.** The earlier assumption that the
S2 fixes and the S3 implementations were uncommitted was wrong: they landed in
`4883b99` (`0.97.3`) and were subsequently reworked by later feature commits
(notably the `0.102.0` concurrent-jobs / warm-worker pool rewrite).

## Finding-by-finding verification (source + tests, current HEAD)

| Finding | Where verified | Status |
|---|---|---|
| S1-R1 / C-1 Windows `OpenProcess` | `instance_guard.py:48-68` — `ctypes.windll.kernel32.OpenProcess` with `None` guards | Fixed |
| S1-R2 / C-4 undersized audio in embedders | `campplus.py`, `redimnet2.py`, `ecapa.py` — 400-sample guard raising `InvalidAudioError` in `embed` **and** `embed_batch` | Fixed |
| S1-R3 / M-2 unreaped timed-out worker | `inference_executor.py` — pool rewrite: `kill()` reaps and sets `_retired`; `release()` shuts retired workers down; `test_kill_reaps_the_child_process` | Fixed |
| S1-R4 STT fp16/fp32 divergence | documented tradeoff, commit `9ec6ce7` (`0.101.28`), `docs/engines/speech-to-text.md` | Documented |
| S1-R5 / L-6 percent > 100% | `jobs.py:271-274` — `min(done, total)` in both `done` and `percent`; `test_parallel_edge_cases.py` asserts 100.0 clamp | Fixed |
| C-2 open redirect in `set_locale` | `ui.py:3968-3980` — rejects `//`, any `\`, `netloc`, `scheme`; `test_locale_route_refuses_offsite_redirects` | Fixed |
| C-3 CSV formula injection | `ui.py` `_sanitize_csv_cell` on every exported cell | Fixed |
| M-1 job-control TOCTOU | `jobs.py` — `pause/resume/stop(job_id)` resolve the handle atomically under the manager lock; routers pass the snapshot's `jobId` | Fixed |
| M-3 unbounded hash read | `enrollment/service.py` `_file_sha256` — 64 KB chunked stream | Fixed |
| M-4 glob metacharacter injection | `ui.py:2848` — `iterdir()` + direct path join, no glob pattern | Fixed |
| M-5 checkbox cannot be disabled | `ui.py:3085-3094` — `max_upload_bytes` (always posted) triggers derivation of the checkbox from form presence | Fixed |
| M-6 SSE discards progress | `app.js` `job` listener — updates `progress` element and status text on non-terminal events | Fixed |
| M-7 benchmark `KeyError` → 500 | `benchmark_config.py:36-37` — `KeyError` caught, re-raised as `ValueError`; `test_builtin_smoke_rejects_unknown_metric_with_422` | Fixed |
| L-1 SQLite connection leak | `database.py:147-151` — `OperationalError` closes before re-raise | Fixed |
| L-2 rate-limiter LRU eviction | `rate_limit.py:37-46` — limited clients re-inserted into the LRU order | Fixed |
| L-3 unencoded redirect query params | `ui.py` — `quote_plus` on `speaker_id` / `source_id` / `job_id` redirects | Fixed |
| L-4 case-sensitive `Bearer` prefix | `auth.py:42` — `header.lower().startswith("bearer ")` | Fixed |
| L-5 `/ready` information disclosure | `system.py:159-169` — logged server-side, generic sanitized body; `test_ready_does_not_leak_exception_text` | Fixed |
| S3 Proposals 1–4 (single-pass pipeline, `embed_batch`, zero-disk streaming, Simhash precompute + popcount LUT) | `speaker_engine.process_with_tracks`, `embed_batch` in all three embedders, `live_stream.window_audio` (+ `test_live_stream.py`), `matching._POPCOUNT_8` + cached codes in `numpy_search.py` | Implemented (committed in `4883b99`) |
| S3 Proposal 5 (lazy model loading) | not implemented; tracked as S1-9 in `ISSUES.md` and not in `docs/plans/TODO.md` scope | Open (low priority, by design) |

**Test evidence at verification time:** `pytest tests/unit` — 899 passed (includes the
targeted regression guards listed above).

## Report files

The three session reports moved here from the repository root / `docs/`:

- [session-1-verification.md](session-1-verification.md) — parallel execution & test coverage
- [session-2-bug-security-scan.md](session-2-bug-security-scan.md) — repository-wide bug & security scan
- [session-3-optimization.md](session-3-optimization.md) — optimization, bottlenecks & pipeline design

They are historical session records, not open plans: the authoritative per-finding log is
[`ISSUES.md`](../../ISSUES.md) and the optimization log is
[`OPTIMIZATIONS.md`](../../OPTIMIZATIONS.md). Note the reports predate the repository move —
their internal links point at the old `c:/Users/topas/Desktop/voiceProject` checkout and at
`docs/sXr.md` paths that no longer exist; the file locations above are canonical.

## Residual observations (no action taken)

- `ui.py:3091` `elif "allow_local_file_dialog" in form:` is effectively unreachable for the
  real admin form (which always posts `max_upload_bytes`); left as defensive pre-existing code.
- The session reports' internal file links are stale (old machine paths, pre-move `docs/`
  locations) — historical records, not corrected.
