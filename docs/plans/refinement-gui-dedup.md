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
- The Phase 5 app.js polish (0.114.2): one `bindAll()` for the twin
  `DOMContentLoaded`/`htmx:afterSwap` bind blocks, `initChart` calling `readPayload`
  instead of re-parsing the payload script tag, and every match-player reset routing
  through `stopMatchAudio()` with the shared playback-failure warning naming the
  control that failed.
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

**Feasibility: medium. Value: low–medium.** The two surfaces already delegate the
real work to `sa_app.audio_import.fetch_url` / `stage_upload`; what is duplicated
is the call-site wiring (config extraction, `run_in_threadpool` wrapping, the
read-one-past-limit size check) and the error mapping. The mapping genuinely
differs (JSON 4xx detail vs HTML redirect with a notice), and the surfaces read
from different upload types (FastAPI `UploadFile` vs Starlette's), so the core
would own only the fetch/stage invocation plus the size gate, taking a callable
reader. Estimated ~40 lines removed for ~30 added, plus tests for the core's
domain-error contract. **Decline criterion:** if the only benefit is the size
check being in one place, leave it — it is a two-line guard duplicated once,
not three times.

- [ ] Audit the two surfaces for hidden differences (transcoder creation,
      `create_transcoder` reuse, progress/status reporting) before touching them.
- [ ] Extract two core functions in `sa_app.audio_import`; move the size gate
      into them.
- [ ] Rewrite `imports.py` and `ui.py` to call the core and map exceptions.
- [ ] Add `test_audio_import.py` cases for the domain-error contract (oversize,
      disabled, rejected container).
- [ ] Run `test_imports_api.py`, `test_imports_ui.py`, `test_new_ui.py`.

### Phase 2 — Template deduplication (`fix`/`maint`)

- [ ] Extract `partials/reference_player.html` — **feasible, medium value.**
  The macro in `catalog.html` and the candidate rows in `job_detail.html` repeat
  the same player/select/noscript block, but with different button types
  (`match-play-btn`/`data-speaker-play` vs `candidate-play-btn`/`data-candidate-play`),
  different element ids, and different wrapper classes. A partial parameterised by
  `button_class`, `button_data_attr`, `select_id`, `playback`, `speaker_name`,
  `speaker_id`, `missing_label` covers both; the include passes these via pre-set
  context variables (the established pattern — `{% import %}` is deliberately
  avoided). Render-equivalence check against both shapes before committing.

  - [ ] Inventory the parameter set from both call sites.
  - [ ] Write the partial; rewire catalog and job_detail; verify
        whitespace-normalised render diff on both.
- [ ] The source-context card (enroll/analyze) — **feasible only with
  restructuring.** The two copies are byte-identical through the `<dl>` and then
  diverge: each page keeps `<section>` open for its own form. An include would
  split an open tag. **Decision needed:** restructure both pages to close the
  card before the page-specific parts. Low priority — ~15 lines of identical
  `<dl>`. If not restructured, decline with reasoning.
- [ ] The reference-delete button (2) — **feasible, low value.** Two sites
  (`catalog.html`, `speaker.html`), differing only in the speaker id variable
  name. A partial taking `speaker_id` and `reference_id` removes the inline
  form. Cross-file include with pre-set variables works.
- [ ] The cutoff-effect table rows (2) — **declined.** Two tables
  (`source_analysis_content.html`, `enroll_filter_preview.html`) with the same
  four-row shape but different field namespaces (`thresholds.*` vs
  `evaluation.*`) and different labels. Extracting would require a normalised
  row list passed from each page. Structural, not byte-identical; cost exceeds
  drift risk.
- [ ] The select-all button pair (3) — **declined.** Three pairs use three
  different JS contracts (`data-select-scope` / `data-select-toggle` /
  `data-duplicate-select`). A shared partial would need a mechanism parameter
  and would hide which JS hook is in play.

### Phase 4 — Backend decisions and shared utilities

Not gated:

- [ ] `compare_configs` is test-only but already tracked by the TODO item "Surface which
  extraction parameters a config mismatch covers" — fold into that, do not double-plan.

## Out of scope (recorded, not planned)

- `js_strings()` ships the whole translation catalog (all keys, both languages)
  to every page while `app.js` reads roughly eighteen; trimming it to the keys
  the scripts use is a payload-size decision the owner has not asked for.
- `snrDb`, per-reference `displayName`, `speakerId`, `modelKey` in `serialize_reference` are
  unread in-repo but are public v1 JSON surface; removal is an API contract decision.
- Legacy redirect endpoints and asset redirects: documented transition compatibility
  (`docs/interface/api-and-ui.md`), kept.
- No dead CSS classes, dead JS selectors, or orphan templates were found at audit time.
