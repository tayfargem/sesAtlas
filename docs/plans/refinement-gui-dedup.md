# GUI and implementation refinement: redundancy, duplication, stale code

Full-codebase audit (2026-10-16, re-verified against 0.106.1) of the operator UI, its router,
`i18n.py`, `app.js`/`app.css` and the engine packages found one behavior bug, a family of
record-name redundancies in the GUI lists, duplicated template and router logic, and a set of
dead members. This plan tracks the remaining work; each phase ships as its own commit series
with `fix`/`maint` pairings.

Already delivered by this effort (the 0.106.x, 0.111.x and 0.116.x series; exact versions in
CHANGELOG.md):

- The plan file itself (this document).
- The behavior bug: the speaker detail page read its "settings the speaker was
  enrolled with" through `serialize_reference`, which never emitted `extractionConfig`, so the
  newest reference's stored settings were silently never used and the page always fell back to
  the profile's. The page now reads the raw record's `extraction_config`, as the v1 API does.
- The record-name redundancies and dead payload fields (Phase 1 of the audit):
  the speaker reference row no longer repeats the filename stem as a parenthesised
  `recordingId` or repeats the source name; job progress, jobs-row links, the speaker lede,
  the duplicates card and the source-row tooltip each say a thing once; context keys no
  template reads are gone.
- Twelve stale translation keys (Phase 5.1 of the audit): `error.merge_same_speaker`,
  `result.summary.processed`, `result.dash`, `job.kind`, `job.results_soon`, `spk.updated`,
  `src_analysis.size_eyebrow`, `cat.dup.audio_retained`, `cat.apply`, `common.back`,
  `common.name`, `adm.detail`, plus the two the removed jobs column orphaned
  (`jobs.open`, `jobs.view`).
- The Phase 2 form dedup (0.111.x): `partials/job_detail.html`'s two candidate-row
  branches collapsed into one loop over a normalized candidate list (a speaker without
  a candidate list is its own single candidate; the identity-only branch's latent
  duplicate select id is gone), `partials/source_picker.html` for the source-chooser
  form shared by the enroll, analyze and source-analysis screens, and
  `partials/config_summary.html` for the byte-identical active-config card on the
  admin settings page and the advanced settings form.
- Phase 3 in full (0.111.x): the router micro-helpers (`_request_locale`,
  `_truthy`, `_known_speaker_ids`, `_reference_counts`), `_find_source` /
  `_page_source` folding the source-lookup and usability guards (with
  `test_mutations_reject_sources_that_cannot_run_them` covering the previously
  untested rejection branches), the shared `serialize_profile` payload builder in
  `serializers.py` (the public v1 JSON contract is kept via `include_updated_at`),
  and the module-docstring rewrite. Two Phase 3 candidates were evaluated and
  declined: `_catalog_mutate` (the ten catalog mutation routes carry three different
  exception contracts and mixed sync/async bodies — a uniform wrapper would silently
  change error semantics) and `_workflow_source_context` plus the background runners'
  claim/lease/run/finish skeleton (the launch side is already unified and the runners
  share only a seven-line linear frame the benchmark runner cannot use).
- The 0.116.x audit round (second full audit, re-verified against 0.114.1): the
  behavior fix that `api.intra_job_workers` — the knob the one-page settings screen
  edits — never reached enrollment jobs (they fell back to `enrollment.workers`
  because no app-layer caller passed `max_workers`); all six engine call sites in
  `enroll_data_source`/`run_gsm_enroll` now resolve through one `_intra_job_workers`
  helper that `run_analysis_batch` also uses, with
  `test_enrollment_runs_honor_the_intra_job_workers_knob` failing on the pre-fix
  code (0.116.1, owner chose "honor the settings knob" over document-only). The
  members the recent series orphaned: `JobManager.writer_handle`,
  `advanced_field_groups`, fifteen stale translation keys, and the dead partial
  payload keys (source-inventory `request`/`source`, the source browser's `request`
  trio, the source-analysis swap carrying the full-page `error`/`unusable_notice`
  pair that duplicated its `region_*` keys) (0.116.2). `partials/pagination.html`
  for the pager nav the catalog speaker table and the source-analysis folder list
  had copied verbatim, and `partials/source_fields.html` for the source add/edit
  field group (0.116.3, see Phase 2). The router round: the GSM speaker-row naming
  in one `_gsm_speakers` helper, the jobs screen's active-job loop as
  `_region_jobs(kind=None)`, `enrollment.py` importing the `_checkpoint` helpers
  instead of re-declaring them, the legacy pause/resume/stop trio on one
  `_control_primary_job` that keeps each endpoint's exact 409 wording, the four
  progress lambdas as `partial`s, and one `AnalysisMetric` `Literal` as the metric
  vocabulary source for `ANALYSIS_METRICS`, the three batch `Form` annotations and
  the stream-control check (0.116.5). Two candidates were evaluated and declined:
  folding the legacy no-id job controls into `_control_job_by_id` (their failure
  text and post-action response differ — public v1 surface, kept byte-for-byte),
  and unifying the truthy-string sets across `ui.py`, `analysis.py` and
  `advanced_settings.py` (no layering-clean home; three one-line constants).

The audit also found dead backend members — `supports_streaming` on both engine bases, the
streaming handler's `window_path`, `TwoSpeakerMetrics`, the unused tag constants, and the
test-only repository lookups (`get_active_references`, `get_enrollment_run`) — but rule 5 and
the existing TODO item "Decide the fate of the pre-existing dead code" defer pre-existing dead
code to an owner decision, so they are folded into that item's inventory below instead of being
deleted here.

Obsoleted before execution by 0.104–0.106 (found by the audit, fixed independently): the
per-kind job launchers (was Phase 3.5), the retained-audio player copies (was Phase 2.1,
superseded by source-file playback), the frontend dead-CSS residual (was Phase 2.4).

## Remaining phases

### Phase 2.5 — Import staging, one core (`maint`)

- [ ] The UI import routes (`ui.py`) and the JSON import API (`imports.py`) each
  hand-roll the same `fetch_url`/`stage_upload` calls with the same parameter
  sets and the read-one-past-limit upload size check; only the error mapping
  differs (JSON 4xx detail vs HTML redirect with a notice). A shared staging
  core per input kind (URL, upload), taking the config and returning the
  imported record or raising, would leave each surface with just its mapping.
  The same shape was declined for `_catalog_mutate` because of three exception
  contracts; here there are exactly two and they are the surfaces' own, so the
  core raises domain errors and each router maps them.

### Phase 2 — Template deduplication (`fix`/`maint`)

- [ ] Extract `partials/reference_player.html` for the "player + multi-recording select +
  noscript fallback" block that `catalog.html`'s `match_speaker` macro and the job match
  tables still repeat (post-0.105.0 shape: source-file playback links). The three
  remaining sites differ in button type, labels and surrounding cells, so the macro needs
  a careful parameter inventory first.
- [ ] The source-context card (enroll/analyze): the two copies diverge right after the
      `<dl>` — each page keeps the `<section>` open for its own conditional content — so
      an include would split an open tag across files. Only worth extracting if the cards
      are restructured to close before the page-specific parts.
- [x] Extract the source add/edit field group (2) and the pager nav (2) —
  `partials/source_fields.html` and `partials/pagination.html`, 0.116.3; both verified
  content-identical against the previous templates (whitespace-normalised render diff
  over the add and edit shapes).
- [ ] The reference-delete button (2, needs a
  cross-file macro import — the codebase currently uses includes only), the cutoff-effect
  table rows (2), and the select-all button pair (3, same import caveat).

### Phase 4 — Backend decisions and shared utilities

Decision-gated (owner answers needed before code):

- [x] Pre-existing dead code — resolved in 0.114.3 with the owner's sanction
  ("resolve all"). Removed: `sa_stt/types.py` (a pure re-export module with no
  importers), `_top_indices`, `HUMAN_TAG`/`ROBOT_TAG`, `supports_streaming` on both
  engine ABCs, `TelephonyLiveStreamHandler.window_path`, the `TwoSpeakerMetrics`
  dataclass (the module's functions are alive; the dataclass had no users), the
  test-only `get_active_references`/`get_enrollment_run` repository lookups,
  `sa_speaker/cohort.py` (S-norm was never wired into matching; deleted with its
  test), the legacy `float` union and `threshold` kwarg on `SpeakerVerifier`, and
  the `embedding.l2_normalize` config field (set in `base.yaml`, read by nothing —
  removed from both; a custom profile that still sets it now gets a StrictModel
  error naming the key). Two audit claims did not survive re-verification and were
  **not** acted on: `embedding.batch_size` is wired through the embedder factory,
  and `faiss.use_gpu` is read by `_maybe_to_gpu`/`_maybe_to_cpu`. "Unreachable
  guards": none identified on re-verification beyond deliberate defensive branches
  that carry `pragma: no cover` and a reason; likely already removed in the 0.111.x
  series.

Not gated:

- [x] Consolidate duplicated utilities (0.114.2 + 0.116.4): `_now()` (2) and the chunked
  file sha256 (2) now live in `sa_core/utils/artifacts.py` (`utc_now_iso`, `file_sha256`),
  and the STT/TTS `_sweep_expired` verbatim copy is one `sweep_expired_date_folders`. The
  call sites keep their private names as thin aliases so the diff stays reviewable.
  0.116.4 finished the list: the run-id/date-folder store creation is
  `new_run_directory` (both engine stores call it), the recursive audio-file walk (the
  three enrollment scanners, the CLI and the data-source registry) is
  `sa_core.audio.iter_audio_files` with one `AUDIO_SUFFIXES` set (the registry's own
  copy and `batch.AUDIO_EXTENSIONS` are gone), and the folder-name→speaker-id extraction
  (batch, owner, data-source registry) is `sa_core.utils.speaker_ids.speaker_id_from_folder`.
  One deliberate behaviour change: a `speaker_pattern` whose optional capture group does
  not participate now skips that folder — the same semantics owner and the registry
  already had — instead of aborting the whole batch with a misleading "has no capture
  group" error; the genuine no-capture-group case is still rejected, once up front.
  The CLI's `register-recording` now resolves walked paths to absolute ones, matching
  every enrollment scanner.
- [ ] `compare_configs` is test-only but already tracked by the TODO item "Surface which
  extraction parameters a config mismatch covers" — fold into that, do not double-plan.

### Phase 5 — app.js polish (`maint`)

Delivered in 0.114.2:

- [x] One `bindAll()` for the twin `DOMContentLoaded`/`htmx:afterSwap` bind blocks. The twin
  listeners were byte-identical copies, so a binder added to one and forgotten in the other
  bound only on first load; `test_new_ui.py` used to pin the duplication by counting two
  `bindSelectToggles();` calls and now asserts one `bindAll` bound to both events.
- [x] `initChart` calls `readPayload` instead of re-parsing the payload script tag.
- [x] Every match-player reset routes through `stopMatchAudio()` (the speaker player repeated
  the bookkeeping inline), and the shared playback-failure warning names the control that
  failed — "Candidate audio" was wrong for half the buttons. Verified in Chromium by
  `test_the_merge_list_play_button_plays_the_referenced_recording` (click → playing, click →
  stopped).

## Out of scope (recorded, not planned)

- `js_strings()` ships the whole translation catalog (all keys, both languages)
  to every page while `app.js` reads roughly eighteen; trimming it to the keys
  the scripts use is a payload-size decision the owner has not asked for.
- `snrDb`, per-reference `displayName`, `speakerId`, `modelKey` in `serialize_reference` are
  unread in-repo but are public v1 JSON surface; removal is an API contract decision.
- Legacy redirect endpoints and asset redirects: documented transition compatibility
  (`docs/interface/api-and-ui.md`), kept.
- No dead CSS classes, dead JS selectors, or orphan templates were found at audit time.
