# GUI and implementation refinement: redundancy, duplication, stale code

Full-codebase audit (2026-10-16, re-verified against 0.106.1) of the operator UI, its router,
`i18n.py`, `app.js`/`app.css` and the engine packages found one behavior bug, a family of
record-name redundancies in the GUI lists, duplicated template and router logic, and a set of
dead members. This plan tracks the remaining work; each phase ships as its own commit series
with `fix`/`maint` pairings.

Already delivered by this effort (2026-10-16, the 0.106.x series; exact versions in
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

### Phase 2 — Template deduplication (`fix`/`maint`)

- [x] Collapse `partials/job_detail.html`'s two candidate-row branches into one loop
      over a normalized candidate list (a speaker without a candidate list is its own
      single candidate); verified content-identical rendering across multi-candidate,
      identity-only and unknown-identity shapes. Also removes the identity-only branch's
      latent duplicate select id when two rows share an identity.
- [x] Extract `partials/source_picker.html` for the source-chooser form shared by the
      enroll, analyze and source-analysis screens (3 copies).
- [x] Extract `partials/config_summary.html` for the byte-identical active-config card
      on the admin settings page and the advanced settings form (2 copies).
- [ ] Extract `partials/reference_player.html` for the "player + multi-recording select +
  noscript fallback" block that `catalog.html`'s `match_speaker` macro and the job match
  tables still repeat (post-0.105.0 shape: source-file playback links). The three
  remaining sites differ in button type, labels and surrounding cells, so the macro needs
  a careful parameter inventory first.
- [ ] The source-context card (enroll/analyze): the two copies diverge right after the
      `<dl>` — each page keeps the `<section>` open for its own conditional content — so
      an include would split an open tag across files. Only worth extracting if the cards
      are restructured to close before the page-specific parts.
- [ ] Extract the source add/edit field group (2), the reference-delete button (2, needs a
  cross-file macro import — the codebase currently uses includes only), the cutoff-effect
  table rows (2), and the select-all button pair (3, same import caveat).

### Phase 3 — `ui.py` internal dedup (`maint`, biggest line-count win)

- [x] Small helpers: `_request_locale` (4 identical locale-resolution sites), `_truthy`
      (the `{"1", "true", "yes", "on"}` predicate shared by `_query_flag` and the three
      form-flag sites), `_known_speaker_ids` (2 catalog mutation guards), `_reference_counts`
      (2 sites; the call-site comment moved into the docstring). `_q(request, name)` was
      already covered by the existing `_query_flag`.
- [x] `_find_source(request, source_id, require_managed=, require_enabled=)` for the
      source-lookup + usability guard: the five workflow mutation/job routes (enroll submit,
      filters save, filter preview, analyze submit, job re-run's `usable_source`) and the two
      raw lookups (filter-form region, inventory fragment) fold into it, with
      `test_mutations_reject_sources_that_cannot_run_them` covering the previously untested
      rejection branches. `_page_source(request, sources, source_id)` carries the page-GET
      shape (stored choice or query param, disabled reads as absent, unmanaged passes through
      so the page can explain itself); the page GETs keep their `sources` list for the
      unusable-source notice.
- [x] Shared speaker payload builder: `serialize_profile` in `serializers.py` now owns the
      per-model profile row used by both the v1 `GET /v1/speakers/{id}` payload
      (`include_updated_at=True` keeps the public JSON contract) and the UI detail page. The
      remaining speaker/runs/warnings blocks stay per-surface on purpose: their shapes differ
      deliberately (presentation-tuned defaults, keys the page does not show, the UI-only
      centroid-mode profile fallback, the v1-only `includeInactive` gate and fingerprints).
- [x] Rewrite the module docstring (it described the pre-migration specialist pages) and drop
      the local `database_inventory` re-import in the inventory fragment.
- [ ] ~~`_catalog_mutate`~~ — evaluated and declined: the ten catalog mutation routes carry
      three different exception contracts (SpeakerNotFound→404 only; +ValueError→422;
      EnrollmentValidationError+SpeakerNotFound→422), mixed sync/async bodies, and
      single-statement mutations. A wrapper would relocate the try/except lines rather than
      remove them, and a uniform one would silently change error semantics (ValueError
      reaching routes without a handler would turn 500 into 422).
- [ ] ~~`_workflow_source_context` and the background runners' claim/lease/run/finish
      skeleton~~ — evaluated and declined: the launch side is already unified
      (`_queue_ui_job` + the per-kind launchers from the 0.104 series), the page preambles
      differ in their inventory call and everything after it, and the three `_run_ui_*`
      runners share only a seven-line linear frame — the benchmark runner cannot use a
      wrapper at all (no lease, early-fail returns, manifest cleanup in its own `finally`).

### Phase 4 — Backend decisions and shared utilities

Decision-gated (owner answers needed before code):

- [ ] Pre-existing dead code (extends the TODO item "Decide the fate of the pre-existing
      dead code" with this audit's findings): `supports_streaming` on `TurkishSTTEngine` and
      `TurkishTTSEngine`, `TelephonyLiveStreamHandler.window_path`, `TwoSpeakerMetrics`,
      `get_active_references` and `get_enrollment_run` (test-only repository lookups).
- [ ] `embedding.l2_normalize`, `embedding.batch_size`, `faiss.use_gpu`: set in `base.yaml`,
  editable in the advanced form, read by nothing. Wire them in or remove field + YAML key
  (removal is a breaking config change; StrictModel rejects unknown keys).
- [ ] `sa_speaker/cohort.py` (S-norm) is entirely test-only: integrate into matching or delete
  module + test.

Not gated:

- [ ] Consolidate duplicated utilities: `_now()` (2), chunked file sha256 (2), the STT/TTS
  `_sweep_expired` + run-id/date-folder store (verbatim copy), the recursive audio-file walk
  (3), speaker-id-from-folder extraction (3).
- [ ] `compare_configs` is test-only but already tracked by the TODO item "Surface which
  extraction parameters a config mismatch covers" — fold into that, do not double-plan.

### Phase 5 — app.js polish (`maint`)

- [ ] One `bindAll()` for the twin `DOMContentLoaded`/`htmx:afterSwap` bind blocks (~1116).
- [ ] `initChart` should call `readPayload` instead of re-parsing the payload script tag.
- [ ] Route every match-player reset through `stopMatchAudio()`; the shared warn message
  currently says "Candidate audio" even for the speaker player.

## Out of scope (recorded, not planned)

- `snrDb`, per-reference `displayName`, `speakerId`, `modelKey` in `serialize_reference` are
  unread in-repo but are public v1 JSON surface; removal is an API contract decision.
- Legacy redirect endpoints and asset redirects: documented transition compatibility
  (`docs/interface/api-and-ui.md`), kept.
- No dead CSS classes, dead JS selectors, or orphan templates were found at audit time.
