# REST API, web interface and configuration

Status verified: 0.130.3 working tree (2026-12-03)

## Persistent background jobs

Heavy analysis, enrollment and bulk jobs are stored as a job record in the SQLite table at `data/database/jobs.db`: `jobId`, `requestId`, state, progress and an error snapshot. The active job is read
through `GET /v1/jobs/active`, recent jobs through `GET /v1/jobs` and a single job through `GET /v1/jobs/{jobId}`. The `X-Request-ID` of the starting request is kept as the `requestId` correlation
key. Pause/resume/cancel run on the existing controls; cancelled jobs report `cancelled`, failed jobs `failed`. Audio, embedding and identity data are never written to the snapshot.

Several jobs run at once. Up to `api.max_writer_jobs` catalog *writers* (benchmark or enrollment jobs) may be active concurrently alongside up to `api.max_concurrent_jobs` *shared* one-shot jobs
(single-file or batch analysis, TTS, STT), with intra-job work parallelized across `api.intra_job_workers` / `enrollment.workers` threads. A writer beyond `api.max_writer_jobs` is refused with `409
JOB_BUSY`; a shared job beyond the cap with `429 TOO_MANY_JOBS`. The legacy `GET /v1/jobs/active` reports the primary job (a running catalog writer when one runs, else the newest job);
`GET /v1/jobs/active/all` lists every running job and `POST /v1/jobs/{jobId}/pause|resume|stop` control one specific job. Every slot is watched: a handle whose owning thread has died is released at
the next `begin` or progress
poll and reported `failed`, so a lost worker cannot wedge a slot. Async endpoints hand the handle to the worker thread that runs the heavy work (`JobHandle.claim_ownership`, a no-op when already
owned), so the watched owner is the thread that can actually die mid-job. Still-running rows left by a previous process are marked `failed` when the store opens after a restart.

Catalog mutations (merge, auto-merge, bulk delete/restore, delete, purge, reference removal, index rebuild) are gated against the running writer jobs.
They proceed while one-shot readers (analysis, TTS, STT)
run, but are refused with `409 CATALOG_BUSY` while an enrollment runs. While a benchmark runs they are refused with `409 BENCHMARK_ACTIVE` unless the request carries `acceptBenchmarkRisk` (a JSON
field on merge/auto-merge, a query parameter elsewhere): the benchmark is then paused at its next checkpoint, the mutation applied, and the benchmark resumed automatically. A benchmark that does not
park within `api.catalog_maintenance_timeout_seconds` degrades the request to `409 CATALOG_BUSY` with nothing mutated.

The `sa_app.api.audit` logger also writes every HTTP request as a JSON audit record (`requestId`, method, path, status, duration, `jobId` when present). Records contain no request/response body,
audio, embedding or identity data.

With `api.auth_required` on, `/v1/*` requests are protected with an `Authorization: Bearer ...` header. The server-rendered operator UI (`/` and `/ui/*`, including the `/ui/assets` mount) is
deliberately **not** behind that check: a browser cannot attach the header to a navigation or a form post, so requiring it would lock the operator out entirely. In an authenticated deployment the UI
therefore relies on the network boundary (a reverse proxy or a private network) for access control, while the JSON API keeps its token. There is no separate browser session-cookie flow at this stage.
The token comes from the environment variable named by `api.auth_token_env`, never from the YAML. `/health`, `/ready`, OpenAPI and docs paths stay public.

`api.cors_origins` limits CORS headers to the listed origins; CORS runs outside authentication, so preflights need no bearer token and 401/429 responses still carry CORS headers.
`api.rate_limit_requests` enforces a per-IP windowed limit (`429 RATE_LIMITED` + `Retry-After`; `OPTIONS` preflights are not counted). The limiter wraps the bearer check, so failed authentication
attempts (401) also consume rate-limit slots — token guessing cannot outrun the limit. Tracked per-IP windows are capped at `api.rate_limit_max_clients`; the least recently active client is dropped
first, so address churn cannot grow memory. Defaults keep CORS and rate limiting off in development/demo.

Identity decisions leave a durable audit trail: `verify`, `identify` and single-file `process` append one JSON line per decision under `paths.decision_audit` (`data/audit/decisions.jsonl`) —
timestamp, request id, operation, uploaded file name, matched speaker, decision, score, threshold and metric; no audio, embeddings or paths. `GET /v1/audit/decisions?limit=…` reads the newest records
back (newest first), and `api.decision_audit: false` turns recording off (apply-time, no restart). The trail is append-only and rotates externally; treat it as a compliance artifact with the same
retention sensitivity as the catalog itself.

Background jobs persist durably in `jobs.db` next to the speaker catalog. Finished jobs (completed/failed/cancelled) are pruned to the `api.job_history_retention` (default 500) newest rows whenever a
job finishes and at startup, so the file stays bounded; running and paused rows are never deleted. `0` keeps everything.

Every durable launch stores its normalized launch configuration (`config` in the snapshot): UI form launches store their form values, JSON API launches the raw request values marked `via: "api"`
(`sa_app.api.job_configs` types both). A finished job can be re-run as-is through `POST /ui/jobs/{jobId}/rerun`, which validates the stored payload through the typed models and the same source/speaker
checks the originating request applied before queueing a fresh job — the UI re-runs its own launches and, through the shared replay machinery in `sa_app.api.reruns`, JSON API launches too, with the
redirect landing back on the screen that shows the job. It can also be edited through `?edit={jobId}` on the originating screen (`/ui/analyze`, `/ui/enroll`, `/ui/admin/benchmarks`), which reopens
that form pre-filled and labels itself: a notice names the job being edited, links to it and offers a fresh form, so a prefilled form is never mistaken for a new one; JSON API launches map back where
their stored values line up with a form (source enrollment and benchmarks). An edit link that names a missing, mismatched, unmappable or invalid job is ignored and the form renders fresh. Running and
paused jobs show their configuration read-only, because their worker is still live; a re-run beyond the writer cap is refused with the existing busy error. Job cards offer exactly
what the surface can honor: Re-run wherever the stored launch can replay — upload launches consumed their files with their request and offer neither action — and Edit only where a form matches.

JSON clients re-run their launches through `POST /v1/jobs/{jobId}/rerun`, which answers `202` with the fresh job's snapshot. The stored payload is untrusted input, so it is re-validated through the
API's typed models and every boundary check of the original request — payload validation, source existence, entry resolution, the path allowlist, benchmark dataset resolution — runs synchronously
before anything is queued; only the run itself moves to the background, reporting its outcome through the new job's durable result, so a re-run is observable exactly like the original response.
UI-launched jobs are refused there with `409` (the UI re-runs its own); so is a job without a stored configuration — a one-shot recognition request (`/v1/embed`, `/v1/verify`, `/v1/identify`, …) — and
a source that has since been removed (`"The source this job ran on is no longer available"`). An invalid stored configuration or an unreadable benchmark dataset answers `422`.

Every JSON error response uses one shape: `{"error": <CODE>, "detail": <message>}`. Domain errors carry the exception class name or a fixed code (`JOB_BUSY`, `TOO_MANY_JOBS`, `CATALOG_BUSY`,
`BENCHMARK_ACTIVE`, `INFERENCE_TIMEOUT`, `RATE_LIMITED`, …) and may add keys such as `code` or `diagnostics`. Plain HTTP failures map their status to a code (`NOT_FOUND`, `METHOD_NOT_ALLOWED`,
`VALIDATION_ERROR`, …), and request-validation failures report the field errors as the `detail` list. Details are English; the operator UI shows its own Turkish messages instead of forwarding API
details.

## Web screens

The operator UI is Jinja2 templates + packaged static assets. Navigation links are real server-side requests; HTMX does small partial swaps only and is never required (see the hard rules in
[ui-standard.md](ui-standard.md)). Pico CSS, HTMX and Alpine.js load from pinned CDN links; there is no build step.

### Left sidebar

Primary navigation is a vertical left panel between header and content, generated from the `_NAV_ITEMS` dictionary in `ui.py` so the panel and routes cannot drift apart. Twelve entries; every row
shows an inline SVG icon plus a text label. The shell is a two-column CSS grid; below `900px` it collapses to one column with the panel as a horizontal strip.

| Panel entry | Target |
|---|---|
| Workspace / Sources / Enroll / Analyze / Jobs / Catalog | the `/ui/...` screens |
| Source analysis | `/ui/source-analysis` |
| Speech-to-text | `/ui/analyze?operation=transcribe` |
| Text-to-speech | `/ui/tts` |
| Emotion | `/ui/analyze?operation=emotion` |
| Benchmark | `/ui/admin/benchmarks` |
| Management | `/ui/admin/settings` |

Speech-to-text and Emotion are **operations** without their own screen; they deep-link to the `operation` field of the analysis form, so their `active_page` values (`stt`, `emotion`) point at the
operation rather than at the hosting screen. Unknown `?operation=` values are ignored, and the source-picker preserves the deep link through a hidden field. Text-to-speech is a **standalone screen**
(`/ui/tts`) because synthesis reads text, not an audio source, so it has no place in the source-centric analysis form.

### Operator screens

- `/ui/workspace` (`/` and `/ui` redirect here): the source → enroll → analyze workflow. The
  header reports source readiness and catalog coverage next to the primary action. A grid
  card links to the newest job with a durable result.
- `/ui/sources`: CRUD, refresh, enable/disable and inventory preview for folder/SQLite
  sources, served from the allowed data roots (directories and files, hidden files and
  symlinks included). Forms POST without JavaScript; a registered row has Edit / Refresh /
  enable-disable-remove actions. It also carries the shared **Import** panel (below), which
  brings a single file or a link in without registering a folder.
- `/ui/enroll?source=<id>`: background enrollment of all/first-N/selected speakers, with GSM
  role/channel and split modes. Managed folder sources offer a per-source **record-filter
  quick set** (min duration/size, max duration, over-duration policy, head/tail crop), stored
  on the source record and applied from that run on; Save/reset replaces the filter region
  in place via HTMX or PRG without JavaScript. The run also completes inside its page
  region (`#enroll-job-region`) instead of redirecting to `/ui/jobs`. Each identity links to
  `/ui/speakers/{id}`.
- `/ui/analyze?source=<id>`: picks a relative file and runs `identify` / `verify` / `process`
  / `emotion` / `transcribe`. The operation is a radio-card fieldset. The run works inside
  `#analysis-job-region`; rejected submissions show the error next to the form.
  **Fields appear only where the operation reads them**: `metric` is read by `verify` and
  `process`, `speaker_id` only by `verify`, and `identify` evaluates all four metrics
  (`identify_metrics`); the authoritative map is `ANALYSIS_OPERATION_FIELDS` in
  `sa_app.api.analysis`. Every option is preselected from the stored job or the configured
  `search.metric`, so the form names the metric the run will actually score with (an
  "automatic" choice would only resolve back to the same value at submit time and hide
  which metric the resulting score is on). `speaker_id` is a `<select>` of catalog speakers that have a profile
  for the active model. Hidden fields are dropped from the posting (`operation_reads_field`)
  so a stale value is never written to the job record. The file picker is capped at
  `AUDIO_CHOICE_LIMIT` (1000) options and reports the source total.
  An **Import** panel (`<details>`, server-rendered from the live configuration, shared with
  `/ui/sources`) sits above the source picker when `api.import_enabled`: a
  `<form enctype="multipart/form-data">` to `POST /ui/imports/upload`, plus a URL form to
  `POST /ui/imports/url` **only** when `api.import_url_enabled`. Each form carries a hidden
  `return_to` (`analyze` or `sources`, defaulting to `analyze`) that is validated against an
  allowlist. From the analysis screen both stage the file and redirect (303) back to
  `/ui/analyze?source=<id>&file=<relativePath>&notice=imported`, which opens the form on
  the file just imported; from the sources screen they redirect (303) to
  `/ui/sources?notice=imported` and the file appears in the imports source. An import never
  starts a run itself — the same form does, so the operation/metric/speaker controls stay
  meaningful. A rejection re-renders the whole page it came from with the error and the panel
  intact (no region exists to swap for a file that was never staged). The same panel also
  sits on `/ui/enroll` (`return_to=enroll`) with a required **speaker id** field
  (`import_item_name`): the staged file lands under a `{speaker-id}/` subfolder of the
  imports source so the enrollment run can read it as that speaker's recording.
- `/ui/tts`: standalone text-to-speech screen (text in, synthetic audio out). A labelled text
  area with a live character count against `tts.max_characters`, an HTMX submit with an
  in-progress state (`#tts-result` region), and the result as a `playbackToken` audio player
  plus the model, duration, sample rate and processing-time readout. Every result carries a
  non-color-only "synthetic speech" disclosure and the visible Antalia-2 Mini attribution.
  The form is hidden while `tts.enabled` is false; the disabled state explains the
  prerequisite instead.
- `/ui/source-analysis?source=<id>`: duration/size histogram of a folder source (header-only
  reads), with per-metric stats, a Chart.js chart and a no-JS table fallback. `&path=` scopes
  the scan to a sub-folder; the page shows a breadcrumb, a multi-column sub-directory list
  (36/page) and a thresholds card comparing the distribution to the effective enrollment
  config (skip/reject/truncate shares; while the crop window is active the max-duration
  policy is N/A). Same data as `GET /v1/data-sources/{id}/analysis`.
- `/ui/jobs`: persistent history, terminal results, progress controls, CSV export. Running
  cards get a terminal-state notification over SSE (`/ui/jobs/{jobId}/events`) and the
  server re-renders the same HTMX partial; if the stream cannot open or drops, the card
  falls back to 1 s HTMX polling, and with JavaScript off a "Refresh status" link remains.
  Terminal cards carry a result summary (enrollment totals or
  `ProcessingResult.speakers[]`); shapes without countable results (`verify`, `emotion`,
  `transcribe`) show none. Cards show the stored run configuration, and finished jobs
  offer Re-run wherever the stored launch can replay — UI form launches and JSON API
  launches alike, upload launches never — plus an Edit link back into the originating
  form where one matches.
- `/ui/catalog`: search/filter (debounced type-to-filter via HTMX, plain GET fallback),
  bulk select (every selectable list has Select-all / Deselect-all), reference operations and
  the integrity summary. `speakersOnly=1` returns just the speaker table, so the duplicate
  check (the expensive part) is not re-run per keypress; the region is
  `partials/catalog_speakers.html`, included by `catalog.html` so the markup matches.
  **The speaker table is paged and indexed.** Every row carries a checkbox, two links and an
  inline edit form, so rendering the whole catalog made the page slow and unusable; it now
  shows `CATALOG_SPEAKERS_PER_PAGE` (50) rows with the source-analysis pager below it. Rows
  are sorted by `speakerId`, so an **A–Z index** (`?letter=A`) is a range over the list rather
  than a search; ids beginning with a digit share a `0-9` bucket, and only letters that have
  speakers are rendered, so the bar is not 26 dead links. `q`, `letter` and `includeInactive`
  compose, and the pager links carry all three so paging never widens a filter. An unknown
  `letter` is ignored rather than filtering to an empty catalog, and an out-of-range `page`
  clamps to the nearest real page. The heading reports the *filtered* count against the whole
  catalog (`5 / 59`), not the rows on screen, with a `page X of Y` caption for the pager.
  Because the table is bounded, the bulk toolbar is labelled `· on this page` whenever there
  is more than one page: Select-all/Deselect-all reach the rendered rows, and the label says
  so rather than implying a bulk action reaches past the pager.
- `/ui/speakers/{id}`: one speaker's enrollment provenance — identity, per-model profile
  status, the recordings used, the enrollment settings (stored vs current, key-by-key
  diff), enrollment runs and skipped recordings. 404 for unknown id; inactive speakers render
  with a warning. A stored path is a snapshot, not a link; references outside registered
  sources say so.
- `/ui/catalog?duplicates=1`: duplicate-speaker pairs, one tight table regardless of
  threshold. Each row can play both sides' references from their original library
  files, seeking to each reference's recorded speech range (only references that
  still name a registered, present file; others say "no linked recording"). The
  `minScore` GET field really hides weak rows (omitting it falls back to
  `duplicate_score_threshold`; the "Back to threshold" link resets to it); Select-all/Deselect-all work on the filtered
  set. Connected rows are grouped; merging keeps the most-referenced speaker (ties by
  alphabetical order) and is irreversible, so it asks for confirmation — as do the
  speaker/reference deletes. "Merge all candidates" merges every group at once.
  If the cross-check itself fails, the catalog still renders: the page error carries the cause and the card says the check could not be completed,
  rather than treating the missing report as "not run" or disabled.
- `/ui/admin/settings`, `/ui/admin/benchmarks`, `/ui/admin/system`: separated admin
  area. The settings page edits the whole `ApplicationConfig` schema in two tiers: the
  routinely-changed keys render open in a promoted tier at the top, every other key
  lives in a collapsible section group, and no key renders twice. A server-side filter
  (`GET ?filter=needle`) narrows the page to matching keys and reports "shown of total",
  so a narrow result is distinguishable from an empty one; the filter is a GET form of
  its own so it cannot discard an unsubmitted edit. Submitting a filtered page changes only the keys it shows: each control sends its dotted path, so an unchecked box is
  still distinguishable from a key the filter hid. `/ui/admin/settings/advanced` is retired and 307-redirects to the settings page, carrying an active filter along.
  Benchmarks list history per
  run and each run opens `/ui/admin/benchmarks/{id}` (scores, settings, scope, per-speaker,
  confusions, raw report). System shows the service state.

**Recording duration** comes from two sources and the UI does not distinguish them: disk — `soundfile.info` header reads, cached per request (`DurationProbe`), not stored — and database —
`speaker_references.speech_duration_seconds` sum for enrolled speakers. Unreadable files show "—", never 0 s, and unreadable counts are kept separate in totals.

**Theme switch:** a 44 px header button toggles dark/light, `aria-pressed`, stored under `sesatlas-theme`; before first paint a small non-deferred script applies it to `<html>`, so the OS
`prefers-color-scheme` is the fallback and an explicit choice always wins. The palette colours live in one place (`--dark-*`).

**Language switch:** links to `GET /ui/lang/{locale}?next=…` — contract in [ui-standard.md](ui-standard.md) §4a.

**Writer cap reached:** a catalog writer beyond `api.max_writer_jobs` is rejected with a clear 409. The UI names the running writers instead of the English `JobBusyError` text, and the
job strip carries the "concurrent jobs" note plus a count of the running jobs. One-shot jobs beyond `api.max_concurrent_jobs` are refused with 429; the warm-worker pool queues accepted jobs it cannot
yet serve.

**Terminal result card:** four views — waveform (wavesurfer, optional), speaker timeline, match-score chart (Chart.js, optional), result tables — in two columns on wide screens, one column when a side
is missing. The speaker timeline and the emotion strip use the same time scale; internal labels like `SPEAKER_00` are shown as "Speaker 1" or the identity name. Match results are normalised to one row
list for every operation (`identify` `results[]`, `process` `speakers[]`, `candidates[]` envelope, `verify` flat envelope). The identity gauge is server-rendered (decorative arc, accessible text).
`transcribe` renders a click-to-seek transcript (segments grouped by a 0.6 s gap; word timestamps do not exist). Emotion shows a dominant-emotion badge plus the window list and the duration-aligned
emotion strip.

**Transition compatibility:** `/ui/tools` → `/ui/analyze`, `/ui/data` → `/ui/sources`, `/ui/speakers` → `/ui/catalog`, `/ui/library?tab=register` → `/ui/enroll`, `/ui/library?tab=catalog` →
`/ui/catalog`, `/ui/library?tab=coherence` → `/ui/catalog#integrity`, `/ui/workspace?tab=...` → the matching new address, and `/ui/settings` / `/ui/architecture` / `/ui/dashboard` /
`/ui/benchmark-details` → `/ui/admin/settings` / `/ui/admin/system` / `/ui/workspace` / `/ui/admin/benchmarks`, all
307. The `source` query parameter is preserved. Retired CSS/JS addresses redirect to the
packaged `/ui/assets/app.css` / `/ui/assets/app.js`.

## Endpoint reference

| Method/path | Purpose |
|---|---|
| `GET /health` | Is the process alive? It does not have to load the model. |
| `GET /ready` | Is the selected model, the DB, and the VAD/diarization files available? Failures answer 503 with a generic detail; the underlying exception goes to the server log only (the endpoint is auth-exempt). |
| `GET /v1/version` | Application, algorithm contract and active backend version/inventory; per-component resolved device in `devices`; `resources` reports `cpuBudget`, `memoryBudgetMb`, `threadBudget`. |
| `GET /v1/speakers` | Lists the active speakers; `includeInactive=true` also returns the deleted ones. Every row carries a per-person `{modelKey, dimension, profileCount, referenceCount}` breakdown in `models`, and `configMismatch=true` when the active references' extraction config drifted. |
| `GET /v1/speakers/config-status` | Current critical embedding parameters (`currentConfig`), the fingerprint, and the number/list of speakers drifting from the active settings. |
| `GET /v1/speakers/{id}` | One speaker: identity, per-model profiles, references and `settings` (`stored`, `current`, `currentFingerprint`, `mismatch`, key-by-key `diff`). Database read only; 404 unless `includeInactive=true`. |
| `GET /v1/speakers/{id}/runs` | Enrollment runs that touched the speaker, each with resolved `settings` and the speaker's outcome, plus `warnings` for the skipped records. Survives the job record. |
| `GET /v1/coherence` | The shared catalog health report for the Integrity tabs and simple queries. `checks=config,duplicates,thinSpeakers,coverage` (subset, all by default), `minActiveReferences` (default 2). `config` = mismatched fingerprints, `duplicates` = overlapping clusters/suggestions, `thinSpeakers` = below reference minimum, `coverage` = per-model counts/missing keys. Flat `issues` list with `{kind, severity, speakerIds, detail, action}`; unknown `checks` → 422. |
| `GET /v1/embedding-models` | Label/approach metadata of the known embedding models. |
| `PATCH /v1/speakers/{id}` | Updates `displayName`; metadata change, no index rebuild. |
| `POST /v1/speakers/{id}/tag` | Tags the speaker kind `HUMAN`/`ROBOT`; the reserved `ROBOT` profile cannot return to `HUMAN` (see [../engines/enrollment-and-persistence.md](../engines/enrollment-and-persistence.md)). |
| `POST /v1/speakers/{id}/restore` | Restores a soft-deleted person and refreshes the index. |
| `POST /v1/speakers/{id}/purge` | Erasure: hard-deletes the person and every stored trace (profiles, references, sample metadata, run history, any legacy retained reference audio) and rebuilds the index. Irreversible; the response summarizes what was removed. |
| `GET /v1/speakers/{id}/references` | Lists all references (active/inactive) of the person in the active model. |
| `DELETE /v1/speakers/{id}/references/{ref}` | Deletes a reference; the active set and centroid are recomputed and the index refreshed. The last reference cannot be deleted. |
| `POST /v1/enrollment` | Creates/replaces a profile from multiple references. `mode=newPerson` uses the given name as the display name and generates a unique `slug-xxxx` id; the default `existing` appends. |
| `POST /v1/enrollment/batch` | Creates/replaces multiple profiles from a folder layout or a CSV mapping. |
| `POST /v1/enrollment/recording` | Diarizes one recording and enrolls every speaker as a separate persona (multipart `audio_file`; optional `recording_id`, `display_name`). Persona ids are `{recording-id}_s1/_s2/…` (single speaker → the plain id). Re-runs append to the same ids; id collisions fall back to a `-xxxx` suffix. CLI: `register-recording`. |
| `POST /v1/enrollment/gsm-analyze` | Analyzes a GSM phone-folder archive (`directory`, optional `csvOutput`); without `csvOutput` the report lands under `paths.reports` as `gsm-analysis-<timestamp>-<id>.csv`. Subject to `api.allowed_data_roots`. |
| `POST /v1/enrollment/gsm-enroll` | Enrolls a GSM phone-folder archive (`directory`, optional `phoneNumbers` selection); the customer channel is enrolled by default, and `split: true` diarizes instead of using direction channels. Subject to `api.allowed_data_roots`. |
| `DELETE /v1/speakers/{id}` | Soft-delete and index rebuild. Gated like the other catalog mutations (`?acceptBenchmarkRisk=true`). |
| `POST /v1/speakers/bulk` | `{action: "delete"\|"restore", speakerIds: [...]}` — one call, one index rebuild; 404 for missing ids. |
| `POST /v1/speakers/merge` | Moves the source's references into the target (byte-identical audio dropped), recomputes the affected centroids and removes the source id. Gated: `409 BENCHMARK_ACTIVE` while a benchmark runs unless the body carries `acceptBenchmarkRisk: true` (pause → merge → resume); `409 CATALOG_BUSY` while an enrollment runs. |
| `GET /v1/speakers/duplicates` | Re-compares the active catalog (current search backend + `score_speaker`, `speaker_management.dedup_top_k` candidates per person). Pairs above `duplicate_score_threshold` → `autoMergeCandidates` as linked components; between that and `suggestion_score_threshold` → `suggestions`; response adds `metric`, thresholds and `catalogSize`. `enabled: false` when dedup or search is off. |
| `POST /v1/speakers/duplicates/auto-merge` | Re-runs the scan and merges every auto-merge group into its canonical (most-referenced) id; optional `{canonicalIds: [...]}` or `acceptBenchmarkRisk: true` (see the merge gate) selects/confirms the run. References move (byte-identical audio dropped), centroids recomputed, index rebuilt once; per group `{canonicalId, mergedIds, movedReferenceCount, droppedDuplicateCount}`. No group → `status: "NO_DUPLICATES"`. |
| `POST /v1/embed` | Single-audio embedding metadata; raw vector off by default. |
| `POST /v1/imports/upload` | Stages one uploaded audio file (multipart `audio`) under `paths.imports` and returns `{sourceId, relativePath, originalName, transcoded, byteSize}` — the pair the Analysis screen already accepts. A container libsndfile cannot read is transcoded once when `audio.transcoder=ffmpeg`; otherwise 503 naming the setting. 413 over `api.max_upload_bytes`. |
| `POST /v1/imports/url` | Stages one audio stream fetched from `{"url": "…"}`. Requires `api.import_url_enabled` (403 otherwise); the URL is SSRF-screened (422 for a non-public host or a non-http scheme) and only a single item is fetched. Needs the `url-import` extra. |
| `POST /v1/identify` | Single-speaker-stream search; `all_metrics=true` returns all four metrics. |
| `POST /v1/verify` | ACCEPT/REJECT against the claimed single profile. |
| `POST /v1/diarize` | Temporary speaker time segments. |
| `POST /v1/process` | All speaker results and timing after channel/diarization. When `channel_role.enabled` is true, responses also carry top-level `channelRole` (`decision`, `ourChannel`, `customerChannel`, `reason`, `scores`, `margin`, `headSecondsAnalyzed`, `matchedWindowSeconds`, `scopeNote`) and per-speaker `channelRole` (`"ours"` \| `"customer"` \| `null`) while keeping `CHANNEL_0`/`CHANNEL_1` labels unchanged. |
| `POST /v1/process/enroll` | Enrolls one detected speaker of a multi-speaker analysis (JSON: `source`, `speakerLabel`, `mode`, `displayName?`, `speakerId?`). `source` = `{token}` (single upload), `{token, path}` (folder-upload row) or `{path}` (library store or registered folder source). `mode=newPerson` generates a `slug-xxxx` id; `mode=existing` appends the segments to the current person. Enrollment quality checks apply; the strict filter/window rules do not. Unknown `speakerLabel` → 422, expired token → 410, unrecognised path → 422. |
| `POST /v1/emotion` | Acoustic emotion timeline and summary scores per channel/diarization. |
| `POST /v1/transcribe` | Turkish transcript with the selected local STT model and persistent run artifacts. Artifact paths are relative to `stt.output_directory`; date folders older than `stt.retention_days` (default 30) are swept before each run. |
| `POST /v1/synthesize` | Turkish text-to-speech with the pinned Antalia-2 Mini model (JSON `{"text": "..."}`). Single-slot: a concurrent request is refused with `409` rather than queued. The response carries the synthetic result metadata, a `playbackToken` and artifacts relative to `tts.output_directory`; date folders older than `tts.retention_days` (default 30) are swept before each run, and a failed run's directory is removed. Disabled/not-installed → `503`; validation → `422`. |
| `POST /v1/analysis/batch` | Multi-file bulk analysis — one call, all source types. **Multipart** body (folder upload): `operation`, `relative_paths` + `audio_files`, optional `speaker_id`, `metric`, `all_metrics`. **JSON** body: `{"operation", "paths", "source": {"type": "data-source", "id"} \| {"type": "library"}, "speakerId", "metric", "allMetrics"}`. Same five operations; per-file `COMPLETED`/`ERROR` rows inside `{total, completed, failed, results}`; `phase=upload → analyze`. Rows carry the source-root `sourcePath`. Multipart `process` adds a short-lived server-side upload-tree `retentionToken` for `/v1/process/enroll`. |
| `WS /v1/stream` | Processes the 8 kHz PCM16LE stereo telephone stream as one speaker per channel. |
| `WS /v1/stream?emotion=true` | Adds opt-in periodic 10/5-second emotion events. |
| `GET /v1/benchmarks` | Lists recent benchmark runs for the dashboard. |
| `GET /v1/benchmarks/{id}` | Full record of one run; the detail page uses this. |
| `DELETE /v1/benchmarks/{id}` | Moves the run record into the history folder's `trash/`. |
| `POST /v1/benchmarks/{id}/undelete` | Restores a run record from trash. |
| `POST /v1/benchmarks/run` | Runs the test on the selected dataset with temporary metric/threshold overrides. CSV datasets run every manifest row exactly once (`testRuns`/`warmupRuns` ignored, warmup forced to 0); only `datasetPath=__builtin_smoke__` still reads them (default 0/4). |
| `GET /v1/jobs` | Durable job records for the history screen, newest first. |
| `GET /v1/jobs/{jobId}` | One durable job record; the result view reads this. |
| `GET /v1/jobs/active` | Live snapshot of the primary running job (`{"active":false}` when idle): a running catalog writer when one runs, else the newest job. `state` = `queued\|running\|paused\|cancelled`, `phase` = `upload`/`enroll`/`analyze` (the counted unit), `controllable` = checkpoints are taken, so pause/stop can take effect; playable records carry `currentAudioUrl`; `jobClass` = `writer`\|`shared`. |
| `GET /v1/jobs/active/all` | Every running job in the same snapshot shape (`{"active":bool,"jobs":[…]}`, writer first). |
| `GET /v1/audit/decisions` | Newest identity-decision records, newest first (`?limit=`, default 50). Empty when `api.decision_audit` is off. |
| `POST /v1/jobs/pause` | Keeps a controllable running job waiting at the next checkpoint; 409 when none is busy, the job is not `running`, or it is not controllable. |
| `POST /v1/jobs/resume` | Continues a controllable paused job; 409 when none is busy, the job is not `paused`, or it is not controllable. |
| `POST /v1/jobs/stop` | Cancels a controllable job at the next checkpoint (`409 JOB_CANCELLED`); 409 when none is busy or not controllable. |
| `POST /v1/jobs/{jobId}/pause\|resume\|stop` | Per-job controls for one specific running job; 404 when that job is not active, 409 for a non-controllable or wrong-state job. |
| `POST /v1/jobs/{jobId}/rerun` | Re-runs a finished JSON API launch: `202` with the fresh job's snapshot once the stored payload and every original boundary check pass synchronously; `404` unknown job, `409` non-terminal, UI-launched, configuration-less or stale source, `422` invalid stored configuration, upload launches and unreadable benchmark datasets. The replay reports through the new job's durable result. |
| `GET /v1/benchmark-datasets` | Available manifests and the built-in smoke check. |
| `GET/POST /v1/data-sources` | Lists the local inventory or adds a source; synthetic `active-database` and `library-store` entries are listed alongside. |
| `GET /v1/data-sources/preview-speakers` | Unique speaker and skipped-folder preview for a path+pattern (root-protected). |
| `POST /v1/data-sources/select-path` | System file dialog for a local folder/SQLite path; requires `api.allow_local_file_dialog=true` (default). Only one dialog runs at a time — a request while another dialog is open answers 409. |
| `GET /v1/data-sources/browse` | Directories and files under `api.allowed_data_roots` (nothing filtered; directories first). For remote/headless clients. |
| `PATCH/DELETE /v1/data-sources/{id}` | Refreshes, enables or removes the source. |
| `GET /v1/data-sources/{id}/inventory` | People, profiles and audio files in the source. |
| `GET /v1/data-sources/{id}/analysis` | Duration/size distribution + skip/reject/truncate ratios vs. the effective enrollment thresholds. |
| `POST /v1/data-sources/{id}/enroll` | Enrolls all/first-N/selected people; `gsmMode: "split"` diarizes instead of splitting channels. Unknown source id → 404. |
| `POST /v1/data-sources/{id}/process` | Single-audio processing on a safe relative path. Unknown source id → 404. |
| `POST /v1/data-sources/{id}/process-batch` | Bulk analysis (JSON: `operation`, `paths`; optional `speakerId`, `metric`, `allMetrics`); same contract as the `/v1/analysis/batch` JSON body. |
| `POST /v1/library/process` | Bulk analysis over stored reference recordings (paths must stay under `paths.enrollment`, which now only holds audio retained by older versions); alias of the `/v1/analysis/batch` JSON body with `source: {"type": "library"}`. |
| `GET /v1/data-sources/{id}/files` | Source audio files grouped by speaker (playback picker). |
| `GET /v1/data-sources/{id}/audio?path=…` | Validates a relative path and streams the audio; `Range` supported. |
| `POST /v1/playback/retain` | Stores an uploaded audio under a short-lived token; returns `playbackToken`. |
| `GET /v1/playback/{token}` | Serves the retained upload for `api.playback_ttl_seconds` (default 1800 s). |
| `POST /v1/index/rebuild` | Builds the index from the active profiles of the selected model. Gated like the other catalog mutations (`?acceptBenchmarkRisk=true`). |

**Folder-source identity.** The speaker id is the first-level folder name under the root; files may live in intermediate sub-folders, and loose root-level files count as `unassigned`. An optional
`speakerIdPattern` regex extracts the id from the folder name (first capture group); non-matching folders are skipped everywhere (inventory, stats, enrollment, benchmark manifests).
`scripts/generate_speaker_manifest.py` produces benchmark-compatible CSV manifests plus a management-only transcript CSV.

**Audio player.** Single-operation endpoints (`/v1/identify`, `/v1/verify`, `/v1/process`, `/v1/emotion`, `/v1/transcribe`, `/v1/synthesize`, `/v1/diarize`) add a `playbackToken` to the response, so
the audio can be re-listened to via `/v1/playback/{token}`; for analysis endpoints that is the upload, for synthesis the generated speech. wavesurfer is optional and native `<audio controls>` always
work.

**Benchmark report fields.** `report.catalog` (model, registered people, `coverage.*`), `decisionReasons`, `perSpeaker`, `thresholdBlocked` (right person was the best candidate but the answer was
UNKNOWN), `topConfusions`, `similarityStats`, `failedFiles`. Manifests from a folder source are all `is_known=true`, so `unknownRejectionRate` is N/A there. The benchmarks dashboard's threshold/margin
fields auto-fill from the selected metric's stored profile; edits update only that profile.

**Job checkpoints.** Bulk enrollment (`/v1/enrollment/batch`, `/v1/data-sources/{id}/enroll`, `/v1/enrollment/gsm-enroll`, `/v1/enrollment/recording`) and bulk analysis (`/v1/analysis/batch`
multipart/JSON, `/v1/data-sources/{id}/process-batch`, `/v1/library/process`) checkpoint between items: pause holds, resume continues, stop closes with `409 JOB_CANCELLED`; completed items stay
enrolled. Recording enrollment checkpoints between diarized speakers (personas already embedded but not yet committed are dropped on cancel). `/v1/enrollment/batch` moves through `phase=upload →
enroll`; uploading batch analysis through `phase=upload → analyze`; per-file failures do not stop the job. Benchmark runs checkpoint in the progress callback; single-file analysis jobs can be
paused/stopped before the inference starts, and a running inference is never cut. The fixed-header job strip polls `GET /v1/jobs/active/all` every 5 s and shows the phase, percentage, elapsed time,
current file, a linear remaining estimate and a count of the running jobs. A one-shot job waiting for a warm child reports a ``queued`` badge
with a stop control (0.118.0). While a job is paused its record stays busy; a paused writer still holds one of the `api.max_writer_jobs` writer slots, and one-shot jobs beyond the cap
get `429 TOO_MANY_JOBS`.

**Inference isolation.** Analysis endpoints run heavy local model code in a separate child process by default (`api.inference_executor=subprocess`); `504 INFERENCE_TIMEOUT` on
`api.inference_timeout_seconds` (default 600 s), `503 INFERENCE_CRASH` on a signal/bad exit, `X-Request-ID` correlation on responses. A bounded pool of `api.inference_workers` (default 4) warm
children serves many requests without a model load per request, so one-shot jobs run in parallel up to the pool size and queue on the pool beyond that; a child is recycled when the configuration
changes, after `api.inference_worker_idle_seconds` (default 900 s) idle, or when it dies. Environments that cannot spawn a child process use `api.inference_executor=inline` with identical responses.
**Every native-inference route is now isolated:** the single-file `/v1/enrollment`, `/v1/process/enroll` and `/v1/enrollment/gsm-analyze` (0.116.16, 0.117.4, 0.117.6), the enrollment writer jobs
`/v1/enrollment/batch`, `/v1/enrollment/recording`, `/v1/enrollment/gsm-enroll` and `/v1/data-sources/{source_id}/enroll` (0.122.0–0.124.0; upload and manifest materialisation stay in the API
process while VAD + embedding run in the child, with per-file progress hand-back), and the live `WS /v1/stream` process/emotion commands (0.126.0) as per-window one-shot runs with
`channelMode=split_channels`, so a mid-stream child failure surfaces on the existing WS error/close path. A native crash (segmentation fault, CUDA abort) now takes down a replaceable child, not the
API worker itself — the original `ERR_EMPTY_RESPONSE` scenario is no longer reachable through these routes. Run the service under a supervisor/container restart policy and treat repeated child
restarts during enrollment as a model-runtime failure to investigate, not a transient. Details:
[../architecture/architecture.md](../architecture/architecture.md#inference-isolation-subprocess). `api.thread_budget` bounds the local thread pools; while
`null` it is detected from the container's cgroup/CPU-affinity limit and applied before NumPy loads. Details:
[../architecture/architecture.md](../architecture/architecture.md#resource-budget-threads).

## Live telephone stream

On WebSocket open the server announces the expected shape in a `ready` message: the frame format, the supported commands (["process", "reset", "close"]) and, when the emotion engine is active, its
window metadata. The client sends binary parts of full 4-byte stereo frames. `{"type":"process"}` wraps the buffer into a WAV container, resamples to 16 kHz and runs the whole analysis (VAD, STT,
embedding) in the sandboxed child process with both channels split (`channelMode=split_channels`), answering `{"type":"result",…}` before clearing the buffer; an inference failure surfaces as a
`{"type":"error",…}` message on the socket. The process command may carry a `metric` control that selects the matching metric for this run and is validated against `ANALYSIS_METRICS`. With
`?emotion=true` the connection streams `{"type":"emotion",…}` messages per sliding window (`sequence`, `startSeconds`, `endSeconds`, `droppedWindows`, `tracks`) and the process result carries the
matched emotion evidence inline. `{"type":"reset"}` clears without processing, `{"type":"close"}` ends the session. This release accepts chunks, but inference runs in batch on `process`.

HTTP middleware never runs for WebSocket connections, so the stream applies the API policy itself. With `api.auth_required: true` the handshake must carry `Authorization: Bearer <token>` or a
`?token=<token>` query parameter (browsers cannot set headers on a WebSocket handshake); an unauthorized socket is answered with one `{"type":"error","error":"UNAUTHORIZED"}` message and closed with
code `4401`. The query form is a deliberate tradeoff for browser clients: query strings are recorded in access and proxy logs, so with authentication on, treat the server's access logs as secret and
have non-browser clients send the `Authorization` header instead. Each connection also counts against the per-IP rate limit (`api.rate_limit_requests`); a limited socket receives
`{"type":"error","error":"RATE_LIMITED","retryAfterSeconds":…}` and close code `4429`.

## Settings endpoints

- `GET /v1/config`: the running config.
- `POST /v1/config/validate`: Pydantic validation only.
- `POST /v1/config/apply`: builds the new services and swaps them atomically.
- `POST /v1/config/save`: applies and persists to `.gui-local.json` (gitignored).

The same three actions exist on the settings page as `validate` / `apply` / `save` buttons (`POST /ui/admin/settings`), sharing the same atomic write as the JSON API. Validation always runs first; a
rejected form keeps the operator's values and names the guilty key (422). The fields derive from the `ApplicationConfig` schema (`ui/advanced_settings.py`), and each notice reports how many keys the
action changed (`{changed}`), including through the no-JavaScript redirect (`?notice=…&changed=…`).

`app.mode` is **not offered** in the form but stays in the schema: no code path reads it and strict validation rejects unknown keys, so withheld-and-saved is safer than deleting it. Four YAML files
ship (`config/base.yaml`, `config/application-docker.yaml`, `config/application-callcenter.yaml`, `config/demo.yaml` — the authoritative list is in
[../architecture/configuration.md](../architecture/configuration.md)); older profile names are CLI `--set` override sets on `base.yaml`. `extends: base.yaml` still works with deep-merged mappings and
wholesale list/scalar replacement.

`api.allowed_data_roots` (default `data/`) bounds what can be registered as a source; `api.allow_local_file_dialog` (default on) gates the "open folders" picker — close it when the UI is exposed to an
untrusted network. `api.playback_ttl_seconds` (default 1800) sets the upload retention for re-listening, and `api.playback_max_entries` (default 64) caps how many uploads are retained at once: the
least recently inserted entry is evicted to make room and expired entries are swept lazily on every retain, so the store cannot grow without bound between restarts. All four apply immediately via
Apply/Save.

The main profile uses CAM++ and `embedding.device=auto` (CUDA when the same Python environment can actually use it, else CPU). Changing the embedding model rebuilds the index from the compatible
SQLite profiles of the new model; when none are compatible the change still applies, the index starts empty, and the response says `requiresEnrollment=true`. Embeddings are never converted between
model spaces.

The `emotion` group manages SER, the Base/Large profile, the device and the sliding windows. Emotion2Vec scores are not text sentiment; the four-state sentiment derives from them.

When `.gui-local.json` exists it is preferred automatically on the next start; explicit `SPEAKER_CONFIG` always wins.

## External JSON contract

Python models use `snake_case`, HTTP responses `camelCase`. Raw audio and embedding are never logged. Every request carries an `X-Request-ID`. The pipeline collects audio load, preprocessing, VAD,
diarization, embedding, search, decision and total durations.

## Error mapping

| Condition | HTTP |
|---|---:|
| Invalid audio, no speech, enrollment validation | 422 |
| Speaker not found | 404 |
| Model/diarization unavailable | 503 |
| Model size or index metadata mismatch | 409 |
| Upload size exceeded | 413 |
| Embedding rotation disabled by config | 403 |

## Security boundary

No browser session-cookie authentication or role enforcement at this stage. The `/v1/*` API keeps the bearer-token contract while `api.auth_required` is on (default off in dev/demo); the browser UI is
exempt from that token and relies on the network boundary. Before exposing the UI to the internet: TLS, audit retention/access policy, upload malware checks and a biometric-data retention policy are
required.
