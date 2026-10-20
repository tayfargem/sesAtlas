# Architecture and the processing pipeline

Status verified: 0.119.0 working tree (2026-10-20)

## Design goal

The application is an operations/development release that runs as a single Python process,
with providers switchable through configuration. The REST API, the web UI, the CLI and the
benchmark all use the same service factory and the same domain models. Model adapters are
not imported until needed.

## Layers

The application is split into `sa_*` packages: each package carries a single responsibility
and dependencies point one way only. The boundaries are machine-verified by
`tests/unit/test_architecture_boundaries.py`:

```text
sa_app   →  sa_core  +  sa_speaker  +  sa_stt  +  sa_emotion  +  sa_tts
sa_speaker / sa_stt / sa_emotion / sa_tts  →  sa_core
sa_core  →  (no other sa_* package)
```

| Package       | Ownership                                                                                                                                                                                                                                         | Status |
| ------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------ |
| `sa_core`     | Shared primitives: `audio` (reading, duration limits, resampling, channel decision, G.711), `vad` (speech intervals), `diarization` (temporary speaker segments), `utils`, `exceptions`, `types`, `config` (paths/audio/vad/diarization/logging sections) | Moved  |
| `sa_app`      | Host/orchestration layer: `api/` (FastAPI + routers), `ui/` (Jinja templates and static assets), `cli/`, `benchmark/`, `application/`, `orchestration/` (`create_services`), `config/` (`assembly.py` + `loader.py`), `streaming/` (telephony/IVR), `data_sources.py`, `resources.py`, `versions.py`, `_assets/` | Moved |
| `sa_speaker`  | Speaker engine: `embedding`, `search`, `matching`, `calibration`, `identification`, `enrollment`, `persistence`, result types (`types.py`), configuration sections (`config.py`) and the `SpeakerEngine` facade class in `speaker_engine.py` | Moved |
| `sa_stt`      | Speech-to-text: the engine ABC, provider adapters, the artifact-writing service, the `stt` configuration section | Moved |
| `sa_emotion`  | Acoustic emotion and sentiment: the engine ABC, Emotion2Vec/fake analyzers, the window service, result types (`types.py`), the `emotion` configuration section | Moved |
| `sa_tts`      | Text-to-speech: the engine ABC, the `antalia-mini` (Antalia-2 Mini) adapter, the artifact-writing service, the `tts` configuration section | Moved |

The order below explains the layers and today's target packages together:

1. `config/`: YAML loading and Pydantic validation. Sections are owned per package:
   `sa_core.config.models` (shared), `sa_speaker.config`, `sa_emotion.config`,
   `sa_stt.config`, `sa_tts.config`; `sa_app/config/assembly.py` joins them all in
   `ApplicationConfig`, `sa_app/config/loader.py` reads the YAML.
2. `domain/`: audio, segment, candidate and result data models (`sa_core/types` +
   `sa_speaker/types` + `sa_emotion/types`).
3. `audio/`: file reading, duration limits, resampling and the channel decision
   (`sa_core/audio`).
4. `vad/`: speech time intervals (`sa_core/vad`).
5. `diarization/`: temporary speaker segments in one recording (`sa_core/diarization`).
6. `embedding/`: speaker vector from the waveform (`sa_speaker`).
7. `enrollment/` and `persistence/`: reference validation, centroid and SQLite profiles
   (`sa_speaker`).
8. `search/` and `identification.py`: nearest candidates and the open-set decision
   (`sa_speaker`).
9. `pipeline.py`: the host composition root (`sa_app/orchestration/services.py`). End-to-end
   processing (`process`, `diarize`, `verify`, `identify`, `embed`) lives inside
   `sa_speaker.speaker_engine.SpeakerEngine`; `create_services` only adds emotion and
   speech-to-text on top of the engine.
10. `emotion/`: window-based acoustic emotion and derived sentiment analysis
    (`sa_emotion`); VAD/diarization are optionally injected collaborators, backend selection
    belongs to `sa_app.orchestration`.
11. `data_sources.py` (`sa_app`): local folder/SQLite source catalog, inventory and safe
    file resolution.
12. `api/` (REST + FastAPI web UI), `ui/` (Jinja templates and static assets), `cli/`,
    `benchmark/` (`sa_app`): the external surfaces.

`sa_app.streaming.live_stream` (the telephony/IVR frame handler) cannot stay in `sa_core`:
it drives both the speaker pipeline and the emotion service, so it belongs to the host
layer. `sa_core` imports no other `sa_*` package.

## Layout and merge decisions

The source layout was simplified in 0.13.1: `pipeline.py` and `identification.py` became
single root modules; the web UI assets moved from `api/*_ui.py` into the top-level `ui/`
package; the `vad`, `diarization` and `emotion` factories moved into the package `__init__`;
`config/fingerprint.py` into `config.models`; `enrollment/aggregation.py` + `sub_centers.py`
into `enrollment/centroids.py`; `management/dedup.py` under `enrollment/`;
`benchmark/metrics.py` into `runner.py`. `config/loader.py` stays separate as the
schema/loading split.

The operator interface is now served by FastAPI routes in `api/routers/ui.py`, Jinja
templates in `ui/templates/` and CDN-independent package assets in `ui/static/`. This
presentation layer does not rewrite `DataSourceRegistry`, `JobStore` or the `/v1/*`
services; shared behaviour such as source listing goes through `api/source_inventory.py`.
The old Python string pages, inline asset routes and legacy presentation modules were
removed in 0.50.0; old URLs are kept only as 307 redirects to the new pages.

The REST surface follows the same layout: `/v1/*` routes are defined in topical routers
under `api/routers/` (`analysis`, `enrollment`, `speakers`, `sources`, `system`, `stt`,
`playback`) and each route reads its run-time state (`service_state`, `job_manager`,
`job_store`, `data_sources`, `playback`) from `app.state`; routers do not close over
locals from the composition root. `api/app.py` is only the composition root:
`ServiceState`, middlewares, lifespan and the `include_router` calls. The runtime lease
opened per HTTP request is shared through the `request_lease` context variable in
`api/runtime.py`; connections that do not pass through middleware (like websockets) open
their own lease.

The following modules are kept **deliberately separate**; they are not duplicates of each
other:

- `sa_app/api/playback.py`: a server-side store that keeps loaded audio under a short-lived
  token. `sa_app/ui/static/app.js`: the presentation layer that keeps native audio
  controls and lazy-loads the optional waveform and chart enhancements.
- `sa_speaker/embedding/factory.py`: builds the embedder from configuration.
  `sa_speaker/embedding/registry.py`: holds only static provenance metadata, no heavy
  dependency loads.
- `sa_core/exceptions.py`: domain error types.
  `sa_app/api/exception_handlers.py`: mapping those types to HTTP status codes.
- `sa_speaker/search/factory.py` and `sa_stt/factory.py`: provider selection lives in a
  separate file instead of the package `__init__`; it is extended as the real backend count
  grows.
- `sa_app/orchestration/emotion_factory.py` and `sa_app/orchestration/services.py`: concrete
  backend selection and host composition. `sa_speaker/speaker_engine.py` is the engine's own
  composition root; `sa_app` only adds emotion and speech-to-text on top.
- `src/speaker_recognition/`: the temporary compatibility package that carried the old
  import paths during the split; **deleted** in phase 7. Only `sa_*` packages remain under
  `src/`, and `tests/unit/test_architecture_boundaries.py` makes this permanent by rejecting
  any new top-level package.

## Service construction

`sa_app.orchestration.create_services` builds these dependencies:

```text
ApplicationConfig
 ├─ AudioPreprocessor
 ├─ SpeakerRepository (SQLite)
 ├─ SpeakerEmbedder (ReDimNet2 / CAM++ / ECAPA / fake)
 ├─ SpeakerSearchBackend (NumPy / FAISS)
 ├─ VoiceActivityDetector (Silero / pass-through)
 ├─ SpeakerDiarizer (sherpa-onnx / fake / single-speaker)
 ├─ SpeakerIdentifier + SpeakerVerifier
 ├─ SpeakerEngine (`process`, `diarize`, `verify`, `identify`, `embed`)
 ├─ EmotionAnalysisService (Emotion2Vec+ / fake, optional)
 └─ EnrollmentService
```

The **Apply** action on the web settings screen first builds the new service tree
completely. On success it swaps the old service atomically; on failure the running service
is preserved.

## Inference isolation (subprocess)

The analysis endpoints (`/v1/identify`, `/v1/verify`, `/v1/process`, `/v1/diarize`,
`/v1/emotion`, `/v1/transcribe`, `/v1/embed`, `/v1/synthesize` and the data-source `/process`)
and the single-file enrollment endpoints (`/v1/enrollment`, `/v1/process/enroll`,
`/v1/enrollment/gsm-analyze`)
by default do **not** run heavy local model code (native onnxruntime / sherpa-onnx /
ctranslate2) in the API process. When `api.inference_executor=subprocess`, every analysis request flows like
this:

1. The API process only does the `data_sources` safety validation, the temporary upload and
   `JobManager` scheduling.
2. `SubprocessExecutor` keeps a bounded pool of warm `sa_app.api.inference_worker`
   children alive (`api.inference_workers`, default 2; `PYTHONPATH` is set to include the
   package's physical location): each child starts
   with a JSON config snapshot, builds its service tree with `create_services` **once**,
   and then serves newline-delimited JSON requests on stdin, answering with
   newline-delimited JSON outcomes on stdout.
3. The parent sends the request parameters as one line and waits up to
   `api.inference_timeout_seconds` (default 600 s) for the answer, mapping the result:
   healthy output → response; recognized domain errors → the matching status code
   (422/503); worker death → `503 INFERENCE_CRASH`; timeout → `504 INFERENCE_TIMEOUT`;
   every error is correlated with the response `X-Request-ID` header.
4. The warm child is recycled when the configuration fingerprint changes
   (`/v1/config/apply`), after `api.inference_worker_idle_seconds` (default 900 s)
   without a request, or when it dies; the next request then pays one replacement
   spawn and model load.
5. Because the warm child's service tree (and so its `SpeakerEngine`) persists across
   requests, the re-query methods (`identify_metrics`, `detected_speaker_clips`,
   `diarize`, `embed_query`) share a bounded, per-engine **stage cache** keyed by
   `(file sha256, config fingerprint)`: a file already decoded, VAD'd and diarized on
   this child is not re-run from scratch when a later request re-queries it (the two-speaker
   plan C4). It is service-scoped instance state, never global, holds a small bounded number
   of files (LRU), and is dropped with the child on recycle, so a configuration change or a
   new engine always starts from an empty cache.

A segfault or CUDA abort can only kill the child process; the API worker stays up and
keeps serving later requests normally (this closes the root of the `ERR_EMPTY_RESPONSE`
scenario). `api.inference_executor=inline` (active in the demo profile, for tests and
environments that cannot spawn a child process) keeps the historical in-process behaviour and
uses the existing `ServiceState` service tree instead of `create_services`; the two modes
share the same `run_operation` dispatch, so responses are identical.

Single-file enrollment is now isolated like analysis: `/v1/enrollment` (0.116.16),
`/v1/process/enroll` (0.117.4) and `/v1/enrollment/gsm-analyze` (0.117.6) run the whole
operation — VAD, embedding and (for process-enroll) the analysis re-run — in the child. The
remaining faces of enrollment are the progress-reporting writer jobs (`/v1/enrollment/batch`,
`/v1/enrollment/recording`, `/v1/enrollment/gsm-enroll`, `/v1/data-sources/{source_id}/enroll`)
plus the live `WS /v1/stream` emotion branch; they still run VAD + embedding in the API
process because they are multi-file jobs that must hand progress back, or a streaming
channel, whose shapes do not fit the one-shot `run_operation` dispatch yet, so a native
crash on these routes takes the API worker down rather than a replaceable child. The residual
risk and its mitigations are stated in
[../interface/api-and-ui.md](../interface/api-and-ui.md); routing them through the executor
is tracked in `docs/plans/TODO.md`. Diarization is the only stage that runs on the whole file
without bounds, so it is capped with `diarization.max_stream_seconds` (see
`docs/engines/diarization.md`).

## Resource budget (threads)

`os.cpu_count()` reports the host's core count; the Docker `--cpus` / `--cpuset-cpus` limit
is visible only as a cgroup quota or CPU affinity. `sa_app.resources` detects the core budget
from these signals (cgroup v2 `cpu.max` → v1 `quota/period` → affinity → `cpu_count`),
reports the memory budget in MiB, and removes the need to pass machine-specific
`--workers`/thread arguments to the run command:

- `api/__init__.py` exports the automatic thread budget (`detect_thread_budget`: the
  container cores minus `headroom`) as `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`,
  `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS` **before NumPy/OpenBLAS load**; existing
  environment values are not overwritten.
- When `api.thread_budget` (default `null`) is set explicitly it is enforced in every
  analysis child process's environment (`SubprocessExecutor._child_env`); by default the
  child inherits the budget the parent applied.
- The `resources` field of the `/v1/version` response reports `cpuBudget`, `memoryBudgetMb`
  and `threadBudget`.

Heavy work is no longer serialized on a single job slot: one catalog writer (benchmark or
enrollment) runs alongside a bounded number of shared one-shot jobs, and the warm-child pool
serves them in parallel (`docs/plans/multi-job-scheduling.md`). Native thread budgets may
therefore oversubscribe the cores when the pool is saturated; the goal remains that one
uvicorn process plus its inference children share the cores while the API stays
responsive.

## Shared data-source flow

`DataSourceRegistry` keeps a control plane separate from the application database, holding
only source id, type, path, active state and summary statistics in
`data/data-sources.db`. The old `data-sources.json` in the same directory is migrated
automatically when an empty database opens (the file is archived as `.migrated`, quarantined
as `.corrupt` if broken). WAL mode and `busy_timeout` let several uvicorn workers share the
registry concurrently. It does not copy audio files. Active folder sources are exposed to
three consumers:

1. Bulk enrollment processes all/first N/selected speakers by treating the first folder
   level as `speaker_id`.
2. The benchmark dashboard generates a manifest in a temporary file; it is deleted after the
   hash and scope are written to the run record.
3. Single audio operations use the registry id + relative path. The server verifies the
   resolved path stays under the registered root and carries a supported audio extension.

SQLite source transfer only imports compatible centroid profiles of the active embedding
model. Records with a different `model_key` are not converted and are reported as
`INCOMPATIBLE_MODEL`. Transfer does not re-generate raw reference audio or the reference
embedding history.

## The `process` flow

1. `soundfile` reads the file in `float32`, channel-first `[channels, samples]`.
2. The duration policy applies and the signal is resampled to the target rate with
   `resample_poly` when needed.
3. The channel configuration produces mono or independent streams.
4. VAD extracts the speech intervals in every stream.
5. When there is a single stream and diarization is on, sherpa-onnx produces temporary
   speaker segments.
6. Segments are grouped by temporary speaker label.
7. Every segment long enough is embedded separately.
8. The segment embeddings are merged into a centroid and L2-normalized again.
9. The search backend returns the Top-K profiles.
10. The threshold and the Top1–Top2 margin produce the MATCH/UNKNOWN decision.
11. Stage durations and decisions are returned as a structured result.

When SER is enabled, independent 10-second sliding emotion windows are also produced with the
same pre-processing/VAD/channel decision. Mono diarization labels or stereo channel labels
are carried onto the emotion tracks. This branch is independent of the speaker embedding and
the identity decision.

## Deliberate scope limits

- A single Uvicorn worker and an in-process `RLock`; no distributed lock. Uvicorn runs as a
  single process by default; local thread budgets are automatic through `resources`
  detection, so no `--workers`/thread argument is required in the command (see "Resource
  budget"). The limit is enforced at startup: `create_app` claims an `api-instance.json`
  lease next to the job store (`sa_app/api/instance_guard.py`) and a second process against
  the same data directory refuses to start with the remediation options in the error; the
  lease is released on graceful shutdown and reclaimed from a dead owner on the next start.
- Model weights are not bundled into the runtime image or the Git repository.
- Covered by the current bearer-token API authentication and basic API security controls;
  the operator UI is exempt from the token and relies on the network boundary, while browser
  session-cookie authentication, role enforcement and encryption-at-rest are left to
  later phases of the presentation migration.
- The embedding is biometric data; even when raw audio is not stored it must be treated as
  sensitive.
- Transcription is off by default; when an STT provider is selected it runs as a separate
  service branch.
- Data-source paths are a local filesystem capability; the API must not be run exposed to the
  internet.

## Extension points

New providers implement one of the `SpeakerEmbedder`, `VoiceActivityDetector`,
`SpeakerDiarizer` or `SpeakerSearchBackend` ABCs and are added to the matching factory. The
pipeline is unaffected by this change.
