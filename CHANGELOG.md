# Changelog

All notable changes to SesAtlas are documented here. The format follows the project's `{type}(sesatlas MAJOR.MINOR.PATCH)` commit convention.

## [0.130.3] - 2026-12-03

- fix: Apply only the rendered keys on a filtered settings submit and tolerate a failed duplicate check. A filtered admin settings page posts only its own controls, so the submit now carries each rendered dotted path and changes nothing outside that set; an unticked rendered checkbox still means false, while the unfiltered form keeps the strict all-fields contract. The catalog page also stops treating a failed duplicate cross-check as an unrun or disabled check: it keeps listing the speakers and says the check could not be completed, with the cause left in the page error. Adds regression tests for both paths and refreshes the API/UI, recovery and coverage docs.

## [0.130.2] - 2026-12-03

- fix: Restore saved L2 transform setting and align scorer backends. Reintroduce search.l2_transform in the strict config schema so saved profiles and .gui-local.json files load, make FAISS apply the configured transform like NumPy, and include it in the calibration fingerprint. Adds regression tests for saved GUI state, invalid values, backend parity, and fingerprint invalidation; refreshes the L2 docs and coverage report.

## [0.130.1] - 2026-11-24

- fix: Harden IVR channel-role detection, stereo silent-channel handling, and calibration CLI. Tolerate one silent stereo channel in SpeakerEngine.process_with_tracks, cache channel-role reference embeddings thread-safely, add echo_attenuation_db crosstalk guard, keep earliest head windows (default max_windows=12), window and stereo-select reference clips, add --sweep and by_transfer metrics to evaluate_channel_role.py, and record the review in docs/plans/channel-role-hardening.md.

## [0.130.0] - 2026-11-24

- feat: Wire IVR channel role detection into SpeakerEngine and /v1/process payload. Run optional IVR channel-role detection in SpeakerEngine.process_with_tracks, expose SpeakerEngine.detect_channel_role, attach channel_role to ProcessingResult and per-channel SpeakerResult (ours/customer), serialize channelRole on /v1/process when enabled, and update API documentation and tests.

## [0.129.0] - 2026-11-24

- feat: Add IVR-based stereo channel role detection and coin-flip evaluation. Add sa_speaker.channel_role to identify our channel (dynamic TTS IVR + agent) from the un-trimmed stereo recording head with explicit UNDETERMINED abstention, switch application-callcenter.yaml to split_channels, add coin-flip evaluation metrics/CLI, and document the external un-trimmed stereo data request.

## [0.128.4] - 2026-10-26

- fix: Support scalar dictionary mappings in admin settings and document defaults. Add scalar dictionary handling for configuration sections like fusion weights in advanced settings, add fusion i18n label, and provide comprehensive default parameters and ML models documentation.

## [0.128.3] - 2026-10-26

- fix: Remove redundant channel_mode=split_channels overrides across live stream and analysis. Since multi-channel audio directly splits into independent streams by default without correlation downmixing, explicit channel_mode=split_channels parameter overrides in live_stream, router, and op_process are removed.

## [0.128.2] - 2026-10-26

- fix: Remove L2 distance metric and l2_transform from search configuration. Remove L2 distance metric from MatchingMetric, remove l2_transform from SearchConfig schema, update FAISS float similarity and calibration scope, update benchmark metric select options, and update documentation and tests.

## [0.128.1] - 2026-10-26

- fix: Add parametric amplitude normalization and remove hard clipping in audio pipeline. Replace np.clip in AudioPreprocessor and load_audio with parametric amplitude normalization (peak, full_peak, soft_clip, and none) configured via AudioConfig.normalization. Update audio engine documentation and add comprehensive unit tests.

## [0.128.0] - 2026-10-26

- feat: Integrate score-level fusion with CAM++ and ReDimNet2 as defaults. Introduce ScoreFusionConfig supporting weighted_mean, logistic, min, and max strategies, implement MultiModelEmbedder and QueryEmbeddingSet multi-model queries, integrate FusedSpeakerVerifier and FusedSpeakerIdentifier in SpeakerEngine with isolated FAISS indices, and add comprehensive unit test suite.

## [0.127.0] - 2026-10-26

- feat: Add native PyAnnote and NVIDIA NeMo speaker diarization backends. Introduce PyAnnoteDiarizer and NemoDiarizer adapters to sa_core.diarization, expand DiarizationConfig with pyannote and nemo providers, add optional dependency extras, and provide comprehensive unit tests with architecture boundary enforcement.

## [0.126.13] - 2026-10-26

- fix: Remove L2 distance metric and l2_transform from search configuration. Remove L2 distance metric from MatchingMetric, remove l2_transform from SearchConfig schema, update FAISS float similarity and calibration scope, update benchmark metric select options, and update documentation and tests.

## [0.126.12] - 2026-10-23

- docs: Add speech emotion recognition research review and validation strategy reports. Add comprehensive scientific evaluation of the SER subsystem covering architecture audit, academic literature (SSL, WavLM, Whisper), benchmark datasets (including Turkish TURK-SER), and a 6-scenario empirical validation protocol.

## [0.126.11] - 2026-10-23

- fix: Harden emotion recognition with multi-channel downmixing, confidence thresholding, and peak tracking. Resolve stereo flattening bug in Emotion2Vec and fake analyzers by downmixing multi-channel audio to mono, prevent uniform distribution bias towards angry/negative in summarize_scores, introduce confidence_threshold to EmotionConfig, add peak_emotion and peak_emotion_score tracking to EmotionTrackResult, and expand unit test suite.

## [0.126.10] - 2026-10-23

- fix: Harden speaker embedding normalization, matching aggregation, and open-set decision validation. Reject non-finite vectors in L2 normalization, fix zero-weight fallback in matching aggregation, prevent NaN score bypass in decide_identity, and add comprehensive unit tests.

## [0.126.9] - 2026-10-22

- test: Expand unit test suite and boost coverage across core engines and CLI. Add comprehensive unit test suites for CLI commands, emotion benchmark, emotion2vec analyzer, Silero VAD lifecycle, and CampPlus, ReDimNet2, and ECAPA embedders, reaching 89.8% line coverage (87.5% branch-aware).

## [0.126.8] - 2026-10-22

- fix: Fix edge case exceptions, cache concurrency, and job state tracking. Resolve math overflow in matching calibration, race condition in stage cache, worker pool lock contention, worker desynchronization on malformed JSON, and failed job tracking.

## [0.126.7] - 2026-10-21

- fix: Restore database-source profile import and green the failing gates. Data-source enrollment regressed in the executor-routing migration: op_enroll_data_source parsed the database source's SQLite file as a batch-enrollment CSV, so profile import failed with a UTF-8 decode error surfaced as a 422. The child-side op now copies profiles read-only from the source database again (model-key match, dimension check, upsert + index rebuild), covered by a new unit test that fails on the pre-fix code. Also fixes the environment-sensitive fireredvad missing-package test, the missing progress_cb keyword on the InferenceExecutor ABC, the mypy dict-item/assignment errors and the ruff F401/F841 leftovers in the executor-routing slices.

## [0.126.6] - 2026-10-21

- docs: Correct the stale job-model, executor and engine facts from the docs audit. Job slots, executor isolation, VAD backends, STT model key, metrics and thresholds now match the code; stamps refreshed and coverage artifacts regenerated.

## [0.126.5] - 2026-10-21

- docs: Refresh architecture doc stamps and drop the stale Layers status column. Removed the now-meaningless 'Status' column from the Layers table (it carried only an old re-organisation 'Moved' marker). Refreshed 'Status verified' stamps on architecture.md and configuration.md to 0.126.4, and known-limitations.md to 0.126.4. No behaviour or content changes beyond the stale column.

## [0.126.4] - 2026-10-21

- docs: Remove the completed inference-executor item and update VAD alternatives. The inference-executor routing item is done (0.116.16-0.126.0) and is removed from TODO.md. The VAD-alternatives item now notes that FireRedVAD and TEN VAD shipped as selectable backends in 0.120.0. Remaining items need labelled corpora or real call recordings.

## [0.126.3] - 2026-10-21

- docs: Retire the executor-routing plan; move its decisions into proper docs. The plan file is deleted per the plans README convention. Its progress-protocol and channel_mode design decisions move to docs/operations/lessons-learned.md. README.md and TODO.md are updated to reflect the retirement. Native crash isolation now covers every inference route (0.116.16-0.126.0).

## [0.126.2] - 2026-10-21

- fix: Gate emotion computation in op_process on include_emotion. op_process now accepts include_emotion (default None = auto, i.e. compute when runtime.emotion is available). When include_emotion is False the child skips emotion analysis, so the /v1/stream process command can request process-only work without a redundant emotion pass. Existing callers (run_analysis_batch, etc.) are unaffected because the default preserves the previous behaviour.

## [0.126.1] - 2026-10-21

- docs: Record executor-routing delivery in architecture, known-limitations and plan docs. architecture.md now states all enrollment routes and the WS /v1/stream emotion branch are routed through the child. known-limitations.md drops the residual-risk note. executor-routing.md status updated to delivered (0.121.1-0.126.0). README.md and TODO.md updated. Native crash isolation now covers every inference route.

## [0.126.0] - 2026-10-21

- feat: Route the /v1/stream process command through the inference executor (Slice 7). The process command now writes the accumulated PCM to a temp wav and runs the process operation in the child with channel_mode=split_channels (the child builds the split-channels pipeline variant). The emotion branch writes each window to a temp wav and runs the emotion operation in the child. Temp wavs are cleaned up in finally. WS lifecycle, backpressure, generation guards and auth stay in the API process. 74 tests pass.

## [0.125.0] - 2026-10-21

- feat: Add per-request channel_mode knob to the inference protocol (Slice 6). InferenceRequest gains a channel_mode field threaded through the envelope and the dispatch table. The process and emotion operations apply it by building the split-channels pipeline variant inside the child, mirroring the route's existing behaviour. A plain (unset) channel_mode leaves all existing one-shot operations byte-identical. 35 tests pass.

## [0.124.0] - 2026-10-21

- feat: Route GSM enrollment through the inference executor (Slice 5). gsm_enroll_endpoint builds an InferenceRequest(operation='gsm_enroll') and calls execute_request; the child handles directory validation, GSM inventory, split/roles enrollment with progress reporting. state.apply runs after subprocess enrollment. 36 tests pass.

## [0.123.0] - 2026-10-21

- feat: Route batch enrollment through the inference executor (Slice 4). enroll_batch_endpoint keeps upload staging and manifest materialization in the API process (bounded, not native inference) and hands the resolved upload root to a new enroll_batch operation in the child that enumerates entries and enrols each with the progress callback. state.apply runs after subprocess enrollment. 130 tests pass.

## [0.122.1] - 2026-10-21

- maint: Route recording enrollment through the inference executor (Slice 3). enroll_recording_endpoint now saves the upload, builds an InferenceRequest(operation='enroll_recording') and calls execute_request; the child calls runtime.enrollment.enroll_recording with the progress callback. state.apply runs after subprocess enrollment. 100 tests pass.

## [0.122.0] - 2026-10-21

- feat: Route data-source enrollment through the inference executor (Slice 2). enroll_from_data_source and _run_ui_enrollment now build an InferenceRequest(operation='enroll_data_source') and call execute_request; the child creates its own DataSourceRegistry from the config path, looks up the source, applies overrides, inventories, selects entries and enrolls with the progress callback. state.apply runs after subprocess enrollment. reruns._run_api_ds_enroll updated the same way. 83 tests pass.

## [0.121.1] - 2026-10-21

- maint: Refactor run_operation into a per-family dispatch table (Slice 0). Extracted the if-chain body of run_operation into sa_app/api/operations/{analysis,enrollment,synthesis}.py, keyed by operation name in a dict. run_operation is now a thin lookup. No behaviour change; all 30 inference dispatch tests pass unchanged.

## [0.121.0] - 2026-10-20

- feat: Add TEN VAD as a real, selectable `vad.provider`. Wire a `ten-vad`-backed `TenVadVoiceActivityDetector` behind the existing VAD interface and factory, with the model bundled in the wheel (no download), 16 kHz-only, honouring the shared robustness retry ladder and segment hysteresis; add the `ten` extra, config/factory wiring, deterministic unit tests, and the provider documentation in the VAD comparison.

## [0.120.3] - 2026-10-20

- docs: Reflow the markdown documentation to the 200-character wrap limit. Join prose hard-wrapped at ~88 characters and re-wrap every paragraph up to 200 characters across AGENTS.md, the root guides and all documents under docs/, keeping each long row and table cell on a single physical line; whitespace-only, with tables, code blocks, headings, lists, blockquotes and hard breaks left byte-for-byte untouched.

## [0.120.2] - 2026-10-20

- docs: Consolidate the VAD docs into one capability file. Merge the VAD sections of audio-and-vad.md into vad-providers.md; rename audio-and-vad.md to audio.md (audio pipeline only) and vad-providers.md to vad.md (all VAD), de-duplicate channel/timeline content with diarization.md, and repoint all cross-references and source doc comments.

## [0.120.1] - 2026-10-20

- docs: Track the best Awesome-VAD alternatives in the VAD comparison. Add a "Candidates worth tracking (from Awesome-VAD, not selectable)" section to vad-providers.md documenting Brouhaha, FSMN VAD, TEN VAD and Picovoice Cobra with licensing and runtime-fit caveats; advisory only, no provider changes.

## [0.120.0] - 2026-10-20

- feat: Selectable VAD backends with FireRedVAD as the default. Add FireRedVAD as the default vad.provider (firered extra, pinned snapshot downloader, 16 kHz assembly check), keep Silero, and add selectable pyannote/WebRTC placeholders that raise ModelUnavailableError at use. New vad-providers.md comparison with web benchmark data; audio-and-vad, artifacts and README refreshed.

## [0.119.2] - 2026-10-20

- docs: Refine the executor-routing streaming slices to per-request one-shot routing. Rewrite Slice 6-7 to drop the channel-mode streaming protocol: validated that /v1/stream 'process' and each emotion window are one-shot SpeakerEngine.process / emotion.analyze_audio path calls, so they route via the ordinary one-shot dispatch plus a per-request channelMode envelope knob; only the WS lifecycle stays in the API process. Updated TODO/index wording; design-only.

## [0.119.1] - 2026-10-20

- docs: Plan for routing remaining enrollment and streaming surfaces through the inference executor. Slice-by-slice plan (docs/plans/executor-routing.md) for maintenance item #1: progress hand-back + channel-mode protocol extensions, the four writer jobs /v1/enrollment/{batch,recording,gsm-enroll} and /v1/data-sources/{source_id}/enroll, and /v1/stream + WS emotion. Linked from the TODO and plans index; designed, not implemented.

## [0.119.0] - 2026-10-20

- feat: Stage cache for the speaker re-query methods. Memoise the decoded streams and per-stream VAD/diarization segments behind a bounded, per-engine (service-scoped) cache keyed by (file sha256, config fingerprint), reused across identify_metrics, detected_speaker_clips, diarize and embed_query.

## [0.118.5] - 2026-10-19

- docs: Drop the retired refinement plan from the plans index. refinement-gui-dedup.md was deleted on delivery; the README table still linked to it. Moved it to the retired-plans sentence.

## [0.118.4] - 2026-10-19

- docs: Retire the closed Round-2 review record; tidy the plans TODO and index. Removed the delivered GUI/refinement item from TODO.md and added the two-speaker plan's C4 stage-cache item plus the default-embedding-model comparison, which the plan says are tracked in TODO but were missing; enumerated the still-in-process enrollment writer jobs. Deleted docs/plans/check, whose three residual findings were all fixed (Fix log in 0.118.2).

## [0.118.3] - 2026-10-19

- docs: Document the executor-routing and queued-state changes. api-and-ui.md, architecture.md and known-limitations.md now name exactly which enrollment surfaces still run in-process (the writer jobs plus streaming) and that /v1/enrollment, /v1/process/enroll and /v1/enrollment/gsm-analyze are isolated in the child; the /v1/jobs/active state set and job-strip description include the queued state (0.118.0); the Enrol screen's import panel is documented. Stamps refreshed.

## [0.118.2] - 2026-10-19

- docs: Close the residual Round-2 documentation review findings. Re-verified faiss-index-recovery.md against the 0.118.1 tree (content current: 4-file + .json sidecar, scoring_version=3) and bumped its stale 0.91.1 stamp. Corrected the api.max_concurrent_jobs default (5 -> 8) in the multi-job plan to match source and configuration.md. Documented embedding.segment_aggregation in configuration.md and corrected the concurrency-snippet range comments (max_concurrent_jobs and inference_workers have no upper bound; max_writer_jobs and intra_job_workers are 1-32 per source). Rewrote docs/plans/check to keep only the three now-closed residual items with a fix log.

## [0.118.1] - 2026-10-18

- docs: Record the queued-state implementation in the multi-job plan. The 'Not in scope' item 'Persistent queued job state' is now implemented (0.118.0). Moved to a 'Delivered since' note in the plan's Not-in-scope section.

## [0.118.0] - 2026-10-18

- feat: Show a queued state while a job waits for a warm worker. JobHandle gains mark_queued()/mark_running() and 'queued' becomes a first-class state. The warm-child pool flips a job to queued while it blocks on a saturated permit (checking for cancellation every 250 ms so a stop is not stranded), and back to running once a worker is acquired. run_inference passes its handle through execute_request so one-shot jobs report queued instead of 'running at 0 items'. pause()/resume()/stop() handle the queued state (a pause arriving while queued takes effect when the worker is acquired). UI: strip.queued i18n key and job_strip/job_detail templates render the queued state with a stop control. known-limitations.md updated.

## [0.117.7] - 2026-10-18

- docs: Track the gsm-analyze executor slice. /v1/enrollment/gsm-analyze is now routed through the executor (0.117.6); the TODO item lists the remaining surfaces.

## [0.117.6] - 2026-10-18

- fix: Route /v1/enrollment/gsm-analyze through the inference executor (Option B). GSM folder analysis (VAD/channel detection and CSV report) now runs in a supervised child. The parent validates the directory and CSV output paths first. Native crashes can no longer take down the API worker.

## [0.117.5] - 2026-10-18

- docs: Track the process-enroll executor slice. /v1/process/enroll is now routed through the executor (0.117.4); the TODO item lists the remaining surfaces.

## [0.117.4] - 2026-10-18

- fix: Route /v1/process/enroll through the inference executor (Option B). The detected-speaker enrollment endpoint now runs detected_speaker_clips and enroll in a supervised child; the parent resolves and validates the source and speaker existence first. Native crashes in the analysis or embedding stack can no longer take down the API worker.

## [0.117.3] - 2026-10-18

- docs: Refresh the coverage report after the Enrol import. Re-run make coverage so docs/operations/COVERAGE.{md,html} match the source: the Enrol import feature (0.117.0) and the intervening enrollment-executor slices added statements to api/routers/ui.py and api/inference_worker.py. Per-file guard clean, branch-aware total 85.6%, fail_under 72% met.

## [0.117.2] - 2026-10-18

- docs: Retire the refinement plan; move its decisions into proper docs. The plan file is deleted per the plans README convention. Its declined-extraction decisions (reference_player, source-context card, cutoff-effect rows, select-all pair, import staging core, _catalog_mutate, workflow skeleton, legacy job controls, truthy sets) and its when-to-extract pattern move to docs/operations/lessons-learned.md. The out-of-scope API decisions move to docs/operations/known-limitations.md. README.md and TODO.md are updated to reflect the retirement.

## [0.117.1] - 2026-10-18

- docs: Mark Phase 2.5 delivered; plan's open-task list is now empty. Phase 2.5 (import staging) shipped as 0.117.0. All remaining phases are delivered, declined with reasoning, or folded into the TODO item. No open checkboxes remain in the plan.

## [0.117.0] - 2026-10-18

- feat: Import a recording as a new speaker from the Enrol screen. The import panel now also lives on the Enrol screen, carrying a required speaker id so the staged file lands under a speaker subfolder that enrolment can read. audio_import gains import_item_name (a single safe path segment, Unicode-preserving, traversal-proof) and an item parameter on stage_upload/fetch_url/_commit/_unique_path; the UI validates the id before any bytes are written or fetched and renders the new speaker folder ready to enrol. i18n gains the speaker-id label/hint and the missing-speaker error. 147 import/UI tests pass; ruff and mypy clean.

## [0.116.17] - 2026-10-18

- docs: Track the remaining enrollment executor slices. /v1/enrollment is now routed through the executor (0.116.16); the TODO item lists the remaining surfaces and notes the channel-mode extension needed for the streaming ones.

## [0.116.16] - 2026-10-18

- fix: Route /v1/enrollment through the inference executor (Option B). The single-file enrollment endpoint now runs the whole enrollment in a supervised child: the child persists to the catalog and index, the parent reloads its service tree afterward. A native crash in VAD or the embedder can no longer take down the API worker. Inline mode keeps the historical in-process path. The upload-cleanup regression test was retargeted to the runtime module and forced to inline mode.

## [0.116.15] - 2026-10-17

- docs: Mark the declined template items as declined, not open. The reference-player, source-context-card, cutoff-effect-rows and select-all-pair items are converted from open checkboxes to declined bullets with reasoning; only Phase 2.5's five import-staging tasks remain open (in progress). compare_configs is folded into the existing TODO item.

## [0.116.14] - 2026-10-17

- maint: Extract the reference-delete form into a shared partial. partials/reference_delete_button.html for the reference-delete form shared by the catalog speaker table and the speaker detail page; both sites verified content-identical against the previous inline form (whitespace-normalised render diff). 116 template tests pass.

## [0.116.13] - 2026-10-17

- docs: Record the resolved decision and security backlog. Resolves the decision-gated and security items in docs/plans/TODO.md: the operator UI's auth model (bearer token applies to /v1/* only; the UI relies on the network boundary), the CWD-relative default config (checkout fallback, writable state and CLI outputs stay CWD-relative), re-enrollment in centroid mode (replace with warning vs append in multi-reference modes), and the deferrals for Netgsm ingestion, file-vs-file comparison, RBAC, retention scheduling and encryption-at-rest, now stated in known-limitations.md. TODO.md keeps only the genuinely open maintenance work and the data-gated matching/analysis items, each with an explicit gate.

## [0.116.12] - 2026-10-17

- fix: Resolve the default config against a source checkout. _resolve_default_config fell back to config/base.yaml relative to the current directory, so starting uvicorn from a directory other than the checkout root could not find the shipped default. It now falls back to the checkout root's config/base.yaml when the CWD has none; the CWD copy still wins, and the writable .gui-local.json stays CWD-relative.

## [0.116.11] - 2026-10-17

- fix: Exempt the browser UI from the API bearer token. With api.auth_required on, the bearer middleware covered /ui/*, so a browser session got 401 on every screen and the operator UI was unusable in the hardened profile. / and /ui/* (including the asset mount) are now public; the token still protects /v1/*. This is the documented trusted-network UI model, now enforced in code and pinned by a regression test.

## [0.116.10] - 2026-10-17

- docs: Expand the remaining phases with concrete feasibility and task lists. Phase 2.5 (import staging) gets a feasibility/value assessment, decline criterion, and a five-step task list. Phase 2's template items are split into 2a (reference_player, feasible), 2b (source-context card, feasible only with restructuring), 2c (reference-delete button, feasible), 2d (cutoff-effect rows, declined), 2e (select-all pair, declined) — each with reasoning and, where applicable, parameter inventories and render-equivalence checks. Phase 4 and 5 are recorded as fold-in / delivered. No code changes.

## [0.116.9] - 2026-10-17

- docs: Strip completed tasks from the refinement plan. Every item still carrying a checked box in the Remaining-phases section had already been delivered and recorded in the Already-delivered narrative (dead-code resolution, utility consolidation, source-field and pagination partials, app.js polish); the checked boxes are removed so the plan now lists only open work. The plan file's status stamp is unchanged.

## [0.116.8] - 2026-10-17

- maint: Freeze the configuration trees and adopt the effective tree immutably. Closes the "stop mutating the shared configuration at the composition root" debt: StrictModel is frozen, so an assembled tree can no longer be written to after validation, and a regression test asserts the ValidationError. The composition root used to derive calibrated thresholds and the search-stage saturation by writing into the shared config object (leaking into every holder, including operator saves); those derivations are now model_copy trees that create_speaker_engine builds, create_services carries, and state.apply/get adopt, keeping the shared view in sync with what the runtime runs with. apply_calibration returns the derived settings instead of mutating in place; benchmark model selection, benchmark overrides and the smoke-run configuration build their variants through overlays (new overlay_config helper in sa_app.config.assembly, shared with the tests). The config-surface Protocols (SpeakerSettings, EmotionSettings, _ApiAuthSettings) declare read-only members to match the frozen models. Full suite (1133 unit tests, integration), ruff, mypy and the coverage gate pass; the pre-existing Playwright strict-mode failure in tests/integration/test_ui_smoke.py::test_identity_gauge_is_server_rendered_without_javascript persists unchanged.

## [0.116.7] - 2026-10-17

- docs: Record the 0.116.x audit round in the refinement plan. The plan now carries the second audit's outcomes: the worker-knob behavior fix (0.116.1), the orphaned-member deletions (0.116.2), the pagination and source-field partials (0.116.3, with the Phase 2 item checked off), and the router dedup round (0.116.5) with its two declined candidates. The still-open import-staging split gets its own phase with the error-mapping constraint spelled out, and the js_strings payload-size question is recorded as out of scope.

## [0.116.6] - 2026-10-17

- docs: Regenerate the coverage report after the router dedup. Branch-aware total moves 85.5% to 85.6% against the 72% floor after 0.116.5 removed duplicated router code; the per-file completeness guard passes 3/3.

## [0.116.5] - 2026-10-17

- maint: Fold the duplicated router control paths into their shared helpers. Five router-layer copies from the audit: the GSM speaker-row naming that data_source_inventory and the preview endpoint each carried is now one _gsm_speakers helper; the jobs screen's active-job loop is _region_jobs with kind=None (its only difference from the region loops was having no kind filter); enrollment.py imports the _checkpoint helpers workflows.py already defines instead of re-declaring them; the legacy pause/resume/stop trio shares one _control_primary_job that keeps each endpoint's exact 409 wording and post-action snapshot response; and the four progress lambdas are partials like their run_gsm_enroll twins. The matching-metric vocabulary is now one AnalysisMetric Literal in api/analysis.py -- ANALYSIS_METRICS derives from it via get_args, the three batch Form annotations use it, and the stream-control check uses ANALYSIS_METRICS instead of a hand-rolled set. Scoped suites (149 job/UI/analysis tests plus the enrollment and analysis-contract sets), ruff and mypy pass.

## [0.116.4] - 2026-10-17

- maint: Finish the shared-utility consolidation across package boundaries. The recursive
  audio-file walk existed as five hand-rolled `rglob` loops (the three enrollment folder
  layouts, the data-source registry and the CLI), each with its own copy of the suffix set;
  `sa_core.audio.iter_audio_files` and one `AUDIO_SUFFIXES` now serve all of them, so a
  newly supported container reaches the enrollment scanner, the source registry and the
  import staging together. The folder-name→speaker-id extraction existed as three drifted
  copies (batch, owner and the data-source registry); `speaker_id_from_folder` defines it
  once. The run-id/date-folder store creation shared by the transcript and synthesis stores
  is `new_run_directory`, which also stamps both stores' metadata with the instant the
  directory was named rather than a second `now()`. One deliberate behaviour change: a
  `speaker_pattern` whose optional capture group does not participate now skips that
  folder — the semantics owner and the registry already had — instead of aborting the whole
  batch with a misleading "has no capture group" error; the genuine no-capture-group case
  is still rejected, once up front instead of per folder. The CLI's `register-recording`
  now resolves walked paths to absolute ones, matching every enrollment scanner.

## [0.116.3] - 2026-10-17

- maint: Extract the pager nav and the source field group into shared partials. The catalog's speaker table and the source-analysis folder list rendered the same 21-line pagination nav twice since 0.114.1 copied it; partials/pagination.html now owns it, parameterised by the pager payload and its translated aria label. The add-source form and the per-row edit form shared their whole five-field body; partials/source_fields.html renders it once, prefilled when the caller sets form_source. Both were verified content-identical against the previous templates (whitespace-normalised render diff over the add and edit shapes), and the shared fields drop the stray trailing spaces the old edit options emitted.

## [0.116.2] - 2026-10-17

- maint: Delete the functions and translation keys the recent series orphaned. writer_handle (superseded by writer_handles in the 0.107 multi-writer rework) and advanced_field_groups (its grouping loop lives inline in settings_form since the 0.113 one-page screen) had no callers left. Fifteen i18n keys orphaned by the settings merge or unreachable as group titles are gone, along with dead partial payload keys: the source-inventory fragment no longer receives request/source it never read, the source browser drops its redundant request entries, and the source-analysis swap no longer carries the full-page error/unusable_notice pair that duplicated its region_* keys. _top_indices was already gone. Scoped suites, ruff and mypy pass; the parallel backend consolidation work in the working tree is untouched.

## [0.116.1] - 2026-10-17

- fix: Make the intra-job worker setting reach enrollment runs. api.intra_job_workers, the knob the one-page settings screen edits, previously affected only analysis batches and benchmarks: the enrollment paths fell back to enrollment.workers because no app-layer caller passed max_workers. All six engine call sites in enroll_data_source and run_gsm_enroll now resolve their workers through one _intra_job_workers helper (which also replaces run_analysis_batch's inline resolution), so the setting controls every job kind. Regression test test_enrollment_runs_honor_the_intra_job_workers_knob fails on the pre-fix code.

## [0.116.0] - 2026-10-17

- feat: Enable the optional feature stages by default. Turn on the stages the owner asked to ship enabled: speech-to-text, speech synthesis, the benchmark and URL import (the shared base profile carried those edits in an earlier commit). The matching Pydantic defaults move with it, so ApplicationConfig() and config/base.yaml agree. Diarization stays off: it runs on every analysis and would make the core identify flow depend on the sherpa-onnx extra. Safety and privacy switches (api.auth_required, api.expose_embeddings, api.rate_limit_requests, enrollment.store_reference_audio, search.require_calibration, faiss.use_gpu) are untouched. Engine runtimes still load lazily, so boot and worker recycle pay nothing until a feature is first used.

## [0.115.1] - 2026-10-17

- maint: Resolve the dead-code decision: remove every verified-dead member, with the
  owner's sanction. Removed: `sa_stt/types.py` (a pure re-export module with no
  importers), `_top_indices` in the NumPy search backend, the unused `HUMAN_TAG` /
  `ROBOT_TAG` constants, `supports_streaming` on both engine ABCs (defined, never
  called, never overridden), `TelephonyLiveStreamHandler.window_path`, the
  `TwoSpeakerMetrics` dataclass (the rest of `two_speaker.py` is alive and used), the
  test-only `get_active_references` / `get_enrollment_run` repository lookups,
  `sa_speaker/cohort.py` (S-norm was never wired into matching; deleted with its test),
  the legacy `float` union and `threshold` kwarg on `SpeakerVerifier` (tests now build a
  `VerificationConfig` like production does), and the `embedding.l2_normalize` config
  field, which was set in `base.yaml` and read by nothing — removed from both; a custom
  profile that still sets it now gets a StrictModel error naming the key. Two audit
  claims did not survive re-verification and were kept: `embedding.batch_size` is wired
  through the embedder factory, and `faiss.use_gpu` is read by the FAISS backend's GPU
  placement. No unreachable guards were found beyond deliberate defensive branches that
  carry `pragma: no cover` and a reason.

## [0.115.0] - 2026-10-17

- feat: Offer the import panel on the Sources screen as well. An operator registering sources is already in the 'bring audio in' frame of mind, but the file/URL import panel only existed on the Analyse screen. The panel is now one partial included by both screens instead of a second copy, and each form carries a hidden return_to that the endpoints validate against an allowlist: from Analyse the file still opens in the analysis form, and from Sources the operator returns to the source list with a notice, where the imports source shows the added file. A rejection re-renders the screen the form was submitted from so the operator is never displaced by an error. The API surface is unchanged.

Verified: make test 1128 passed; make lint and make type-check clean; make coverage 85.3% branch-aware against the 72% floor.

## [0.114.2] - 2026-10-17

- maint: Deliver the refinement plan's Phase 5 and its not-gated Phase 4. In `app.js`, the
  `DOMContentLoaded` and `htmx:afterSwap` listeners were byte-identical copies, so a binder
  added to one and forgotten in the other bound only on first load; one `bindAll()` is now
  registered on both events. `initChart` re-parsed the analysis payload script tag by hand
  instead of calling the `readPayload` every other reader uses, so the selector could drift.
  The speaker player repeated `stopMatchAudio`'s bookkeeping inline, and the shared
  playback-failure warning said "Candidate audio" even when the speaker player failed — it now
  routes through `stopMatchAudio()` and names the control that actually failed. On the backend,
  `sa_core/utils/artifacts.py` replaces the verbatim duplicates: two `_now()` clocks, two
  chunked file sha256 implementations (64 KiB vs 1 MiB reads — same digest, two definitions),
  and the STT/TTS `_sweep_expired` retention sweep that existed as a word-for-word copy. The
  call sites keep their private names as thin aliases, so a timestamp, digest or sweep behaves
  identically to before; the difference is that a fix to one now reaches every caller.

## [0.114.1] - 2026-10-17

- fix: Page and index the catalog speaker list, and make `<button>` look like
  `<a class="button">`. The catalog rendered every speaker, and each row carries a
  checkbox, two links and an inline edit form, so a large catalog made the page slow and
  unusable. Rows are now sorted by `speakerId`, shown `CATALOG_SPEAKERS_PER_PAGE` (50) at a
  time with the source-analysis pager below the table, and indexed by an A–Z bar: ids
  beginning with a digit share a `0-9` bucket and only letters that have speakers are
  rendered, so the bar is not 26 dead links. `q`, `letter` and `includeInactive` compose and
  the pager links carry all three, so paging never widens a filter; an unknown `letter` is
  ignored rather than filtering to an empty catalog and an out-of-range `page` clamps to a
  real one. The heading reports the filtered count against the whole catalog (`5 / 59`) with a
  `page X of Y` caption, and — because the table is now bounded — the bulk toolbar is labelled
  `· on this page` whenever there is more than one page, so Select-all is not read as
  "select the whole catalog". The button fix is the reason the toolbar looked wrong in the
  first place: Pico styles `<button>` itself and does not style an anchor as a button, so
  `a.button` existed while `button.button` and `button.button.secondary` did not, and every
  real submit button fell back to Pico's full-width primary block — four stacked bars in the
  bulk toolbar, and a `secondary` class on nearly every submit button that did nothing.
  Both element names are now styled, with the destructive variant at
  `button[type="submit"].button.danger` so it outranks the submit rule on specificity rather
  than source order. Also gives the import panel the shared `advanced-group` disclosure and
  `button-row` patterns it had invented class names for, and bounds the native file input to
  its natural width.

## [0.114.0] - 2026-10-17

- feat: Import audio from a local file or a URL, then analyse it like any source file.
  `POST /v1/imports/upload` and `POST /v1/imports/url`, plus an Import panel on the
  Analysis screen, stage a browser upload or a fetched link under `paths.imports`,
  which is registered as a folder data source. Staging as a managed source is what makes
  an imported file analysable, enrollable and re-runnable with no new job type and no
  retention token: the inference executor only receives a filesystem path, and
  `resolve_audio` only accepts a relative path inside a registered folder. An import is
  staged, never auto-run — the redirect returns to the ordinary form with that file
  selected, so the operation/metric/speaker controls stay the single path into a job.
  Adds `sa_core/audio/transcode.py`: an `AudioTranscoder` with a
  `create_transcoder(audio.transcoder)` factory that normalises a container libsndfile
  cannot read (AAC/M4A, WebM — what a phone recording or a YouTube stream arrives as)
  **once at import time**, keeping the hot analysis path dependency-free. The default
  `sndfile` backend behaves exactly as before and names the setting when it refuses.
  This also fixes `.m4a`, which has been in `AUDIO_SUFFIXES` since before the loader could
  read it: with `transcoder: ffmpeg` such files now work on every path, not only on
  import. URL import is opt-in (`api.import_url_enabled: false`) and SSRF-screened:
  http/https only, the **resolved** host must be globally routable (blocking loopback,
  RFC1918, link-local and `169.254.169.254`), a literal address skips DNS, playlists and
  channel tabs are refused, and size/duration are capped with the size limit enforced
  from yt-dlp's progress hook so an oversized transfer aborts mid-download. Backed by the
  optional `url-import` extra; without it the endpoints return an actionable 503 naming
  both the extra and the setting to turn off. Staged files are swept after
  `api.import_retention_hours` at startup, since a container recreated rather than
  gracefully stopped would otherwise accumulate them.

## [0.113.1] - 2026-10-17

- docs: Bring the binding UI standard in line with the one-page settings screen. The settings screen was folded into one page in 0.113.0, but ui-standard.md was not updated with it, and that file is the governing document rather than a description. Rule 11 still referred to the advanced settings page, which no longer exists, and still named app.mode as the only withheld key when NOT_EDITABLE has held five since 0.106.x. The rule now states the shipped contract: one form submitted once, so a promoted and a grouped key can be changed in the same submission; PINNED as an explicit list rather than a derived one, with the reason (a derived tier would make the daily set a side effect of the schema's shape, since search alone is 28 flat keys); a promoted key being moved and never renamed, so the page keeps one name per key; and the withheld keys being listed on the page, because logging vanishing silently reads as an oversight rather than a decision. It also records the GET filter, why it is a separate form from the settings form, and the sticky action bar with validate reporting how many keys would change. Section 8 now lists the screen among the delivered scope and records the retired /ui/admin/settings/advanced redirect alongside the other legacy redirects, and configuration.md no longer calls the screen the advanced settings form. Verified against the running app: 12 promoted controls, 15 section disclosures each with its count, 193 controls in a browser submission, validate reporting 0 and 1 changed keys, one submission setting both app.device and search.faiss.nprobe, a rejection naming the key and keeping the typed value with the active configuration untouched, and Chromium confirming the tier renders 12 controls, the action bar is sticky and on screen at the page bottom, and the filter narrows to 34 controls across 3 groups with no horizontal overflow at 390px. 939 unit tests, Ruff, mypy and make coverage (85.3 percent branch-aware) green; the regenerated COVERAGE pages differ from the committed ones only in the timestamp.

## [0.113.0] - 2026-10-17

- feat: Fold the whole configuration into one filterable settings page. The separate advanced tab is gone: the settings page renders the whole ApplicationConfig schema in two tiers (routinely-changed keys promoted and open at the top, every other key in its section group, no key twice) behind a server-side GET filter that reports shown-of-total. /ui/admin/settings/advanced now 307-redirects to it, carrying an active filter. POST /ui/admin/settings replaces both old form endpoints with one validate/apply/save contract whose notices report the changed-key count, including through the no-JavaScript redirect. Finishes the parked working-tree state: settings_field.html partial and its CSS, the {changed} interpolation in the notices the router already passed, pruned keys orphaned by the merge (notice.runtime_applied, adm.service_settings, adm.settings_sections_label), and tests rewritten from the two-tab contract to the single page (filter, promoted tier, redirect, changed count). Unit suite 1024 passed; branch-aware coverage 85.3% (from 85.2%). TODO.md item removed.

## [0.112.1] - 2026-10-17

- docs: Name the per-job pause, resume and stop endpoints in the enrollment doc. The job-strip paragraph still pointed at the legacy primary-job endpoints; it now names POST /v1/jobs/{jobId}/pause|resume|stop shipped in 0.111.x and keeps the legacy behaviour as a note.

## [0.112.0] - 2026-10-17

- feat: Load the STT and TTS engine models lazily on first use. Completes session-3 Proposal 5 / S1-9, the last open item of the session-audit verification record. The three STT engines (Faster-Whisper, Wav2Vec2, noisy Whisper) and the Antalia-2 Mini TTS engine were the last eager model loaders: create_services constructed them with their heavy backends at every worker boot and recycle even for identify-only traffic. They now follow the pattern the embedders, Silero VAD, the Sherpa diarizer and the emotion2vec analyzer already use: construction stores parameters and resolves the device only, the backend import and model load happen on the first transcribe/synthesize under a lock, and a missing backend or broken model raises the actionable ModelUnavailableError at that point instead of at boot. Metadata reads (/v1/version device reporting) still work unloaded. Regression guards: engines construct without the backend and fail on first use, the model loads exactly once across calls, and construction failures wrap into ModelUnavailableError. Verified in a clean worktree (the main tree carries unrelated in-progress settings-page work whose admin tests are red): full make coverage target 1018 passed, branch-aware total unchanged at 85.2%, per-file guard and the 72% floor green, sa_stt/engines.py 81.2->90.8% and sa_tts/engines.py 90.0->97.3% line coverage. ISSUES.md S1-9 is marked fixed, OPTIMIZATIONS.md Proposal 5 is recorded as completed, the engine docs state the first-use loading and carry refreshed stamps, and the fully closed docs/plans/SESSION_AUDITS_CLEANUP.md verification record is retired (its residual ui.py dead elif removal rides with the in-progress settings-page work in the working tree, which is deliberately not part of this commit).

## [0.111.9] - 2026-10-17

- docs: Retire the delivered plan items from docs/plans. Removed the delivered checkboxes from refinement-gui-dedup.md (the Phase 2 partial extractions and all of Phase 3, delivered in the 0.111.x series, folded into the delivered ledger with the declined candidates recorded) and from multi-job-scheduling.md (Phase 2, delivered as the 0.107.0-0.111.1 series merged in 0.111.2), refreshed the plans README state rows, and deleted the superseded old_review.md and advise.md review records along with the now-stale 0.89.1 provenance line in issues.md. TODO.md was verified item-by-item against the code and left unchanged: every entry is still open.

## [0.111.8] - 2026-10-17

- fix: Remove the misleading "automatic" options from voice matching. `speaker_management.dedup_metric` is now a deprecated no-op: the duplicate scan always scores with `search.metric`, because `duplicate_score_threshold` and `suggestion_score_threshold` are single values rather than per-metric profiles, so an override compared `0.95` against another metric's score distribution. The key stays in the schema so saved configurations keep loading, a load-time warning names `search.metric` as the control to change, and the advanced settings form withholds the dropdown. The analyze page's "Automatic" metric option is gone: every option is preselected from the stored job or the configured `search.metric`, so the form names the metric a run will really score with and the job records it instead of `null`. The catalog duplicate filter's "Auto" link is renamed "Back to threshold", which is what it does — it returns to `duplicate_score_threshold` rather than auto-detecting anything. Identification results now carry the threshold that judged them (`SpeakerResult.threshold`, rendered beside the metric on the result gauge): under the default hybrid metric the bar is 0.82, not the documented 0.7, so a raw 0.84 clears it by 0.02 while the same score under cosine clears 0.7 outright — a score alone did not say whether a match was close to the bar.

## [0.111.7] - 2026-10-17

- docs: Regenerate the coverage report after the source-lookup helpers. Branch-aware total 85.2% against the 72% floor; the per-file completeness guard passes 3/3. The new mutation-rejection test is the first to exercise the unsupported-source branches on the enroll run and the inventory fragment.

## [0.111.6] - 2026-10-17

- maint: Fold the source lookups and the shared profile row into helpers. The five workflow mutation routes and the two raw fragment lookups now resolve their source through _find_source, and the page GETs through _page_source, so the managed/enabled usability rules live in one place; a new unit test covers the previously untested rejection branches. serialize_profile in serializers.py owns the per-model profile row for both the v1 payload (updatedAt kept: public JSON contract) and the speaker detail page. The module docstring no longer describes the pre-migration specialist pages and the inventory fragment drops its redundant local import. The plan records why _catalog_mutate and the runner-skeleton unification were evaluated and declined. Phase 3 of the refinement plan is complete. Full suite, lint, mypy and the coverage guard pass.

## [0.111.5] - 2026-10-17

- docs: Regenerate the coverage report after the router helper extraction. Branch-aware total 85.2% against the 72% floor; the per-file completeness guard passes 3/3. The movement over the previous report reflects the 0.107-0.111 feature series plus the helper extraction, which is line-count neutral.

## [0.111.4] - 2026-10-17

- maint: Extract the repeated UI router micro-helpers. Four small helpers now say each fact once in ui.py: _request_locale folds the four identical cookie/Accept-Language resolution calls, _truthy shares the checkbox predicate between _query_flag and the three form-flag sites, and _known_speaker_ids and _reference_counts carry the catalog guards and the model-keyed reference counts used by the duplicates table and the merge routes. Behavior-preserving; the full unit suite, lint, mypy and the coverage guard pass. Item 3.3 of the refinement plan; the remaining Phase 3 helpers are tracked there.

## [0.111.3] - 2026-10-17

- maint: Collapse the duplicated job match rows and shared form partials. The job detail match table's two 64-line candidate-row branches (multi-candidate vs identity-only) render through one loop over a normalised candidate list — verified content-identical across multi-candidate, identity-only and unknown-identity shapes — and the identity-only branch's latent duplicate select id is gone. The source-chooser form (enroll, analyze, source-analysis) and the byte-identical admin config summary move into partials so the copies cannot drift. Phase 2 of the refinement plan; the remaining extractions and their caveats are tracked there.

## [0.111.2] - 2026-10-17

- maint: Merge the origin/dev multi-job concurrency and CUDA batching series (0.107.0-0.111.1) into the local 0.106.x refinement series. Resolution: version files rebased to 0.111.2 on top of the remote series; the changelog keeps both series in release order; coverage reports take the remote regeneration and are re-generated for the merged tree; the jobs-page context conflict between the local region-jobs refactor and the remote display-jobs feature is combined so /ui/jobs renders all active concurrent jobs through the region-jobs pattern.

## [0.111.1] - 2026-10-17

- test: add multi-job and CUDA batching regression tests and update docs. Add deterministic unit tests for multi-writer job admission, Silero VAD and Sherpa diarizer instance pooling and CUDA execution, variable-length GPU batching across CampPlus/ECAPA/ReDimNet2/Emotion2Vec, FAISS GPU index transfer and fallback, and intra-job ThreadPoolExecutor order preservation; refresh configuration, API/UI, and coverage docs.

## [0.111.0] - 2026-10-17

- feat: parallelize intra-job execution across enrollment, analysis, and benchmark. Add ThreadPoolExecutor-backed intra-job parallelism across EnrollmentService sample loading, enroll_batch, enroll_owner_batch, analyze_gsm_folder, register_gsm_recordings_split, run_analysis_batch, and benchmark _run_rows with deferred search index rebuilds and deterministic output ordering.

## [0.110.0] - 2026-10-17

- feat: enable variable-length CUDA batching across embedders, emotion2vec, and FAISS. Pass batch_size into CampPlus, ECAPA, and ReDimNet2 embedders, add length-bucketed GPU batching across speaker embedders and Emotion2Vec predict_batch, and support GPU-backed FAISS index search when configured.

## [0.109.0] - 2026-10-16

- feat: add pooled thread-safe Silero VAD and Sherpa-ONNX diarizer with CUDA support. Pool Silero VAD and Sherpa-ONNX diarization pipelines across concurrent worker threads to eliminate RNN state and clustering lock contention, and enable CUDA execution providers when available.

## [0.108.0] - 2026-10-16

- feat: render all active concurrent jobs in UI and expose concurrency settings. Update /ui/jobs, /ui/enroll, and /ui/analyze to render all active concurrent jobs via display_jobs and region_jobs, and expose max_concurrent_jobs, max_writer_jobs, and intra_job_workers in /ui/admin/settings.

## [0.107.0] - 2026-10-16

- feat: add multi-writer job capacity and concurrency config. Allow configurable concurrent writer jobs (max_writer_jobs) and intra-job worker pools alongside multi-writer catalog gating and phase 2 execution plan.

## [0.106.13] - 2026-10-16

- docs: Regenerate the coverage report after the refinement series. Branch-aware total 85.0% against the 72% floor, per-file guard passing; the numbers move with the 0.106.x series' dead-code removals and the new speaker-settings regression test.

## [0.106.12] - 2026-10-16

- maint: Delete the fourteen stale translation keys. Twelve keys the 2026-10-16 audit found unreferenced (error.merge_same_speaker, result.summary.processed, result.dash, job.kind, job.results_soon, spk.updated, src_analysis.size_eyebrow, cat.dup.audio_retained, cat.apply, common.back, common.name, adm.detail) plus the two orphaned by the removed jobs-table view column. The plan file's delivered-version references are reworded to the 0.106.x series because parallel commits shifted the numbers.

## [0.106.11] - 2026-10-16

- docs: Document the Windows venv launcher process count and record disposition of Windows test issues. known-limitations.md notes the .venv\Scripts\python.exe launcher produces two OS processes per logical worker (semantics of kill() still hold, so monitor api.inference_workers). ISSUES.md updates: S1-6 marked FIXED with the as_posix fix and boundary-test hardening against stale __pycache__; S1-10 marked DOCUMENTED with the known-limitations reference. Stamps refreshed to 0.106.10.

## [0.106.10] - 2026-10-16

- fix: Harden the architecture-boundary tests against stale source directories. When a directory holds only gitignored __pycache__ leftovers (e.g. src/speaker_recognition/ on a workstation), it was misclassified as a package. The shim check now looks for Python source files, and the 'only six declared packages' check only counts directories that actually contain Python source. Regression guard: boundary tests pass with a __pycache__-only stale dir planted.

## [0.106.9] - 2026-10-16

- fix: Say each record fact once across the operator lists. The speaker reference row no longer repeats the file name stem as a parenthesised recording id nor the source name beside it; job progress, the jobs table's duplicate view link, the speaker lede's type, the duplicates card's repeated catalog size, the source row's hover copy of its visible path and a re-assigned emotion set are each said or computed once. Context keys no template reads are dropped: catalog row and model counts, the speaker page's updatedAt/runId/settings.current and its sources shadow, the jobs page's selected_job alias, the benchmark's completedAt, the partial's error key, and the two i18n keys the removed jobs column orphaned.

## [0.106.8] - 2026-10-16

- fix: Anchor recording-split rerun persona ids to stored voices. Split-registration persona ids followed the speech-duration ranking, so a rerun whose clustering re-ranked the speakers appended one person's voice to another person's persona. Each rerun cluster centroid is now matched against the stored voices of this recording's personas (cosine, greedy one-to-one, new enrollment.registration_rerun_match_threshold knob, default 0.6) before an id is reused; unmatched clusters take the next free pattern slot instead of an existing persona's id. Regression guard: test_rerun_with_swapped_ranking_keeps_persona_ids_with_voices (fails on the pre-fix code, verified by stashing the fix); the resolved docs/plans/issues.md conflict entry is removed in this commit. Gates observed: unit suite 915 passed; make coverage 1000 passed, branch-aware 85.0 percent (floor 72), per-file guard green, COVERAGE docs regenerated; ruff check and format clean. NOT passing: make type-check reports 5 pre-existing mypy errors in src/sa_stt/engines.py (Incompatible types in assignment at engines.py:197 and related) that exist at HEAD and are untouched by this change - the file carries separate in-flight fixes in the working tree. The enrollment-and-persistence.md knob documentation landed via the parallel 0.106.5 docs commit; a configuration.md mention is deferred because that file carries unrelated in-flight edits.

## [0.106.7] - 2026-10-16

- fix: Bind the merge-list play buttons so clicking one actually plays. Every app.js binder shares one dataset.bound marker, so the first binder to see an element owns it: initMedia() runs the transcript-jump binder before bindMatchPlayers(), and the match and candidate play buttons carry a data-seek, so they were claimed by the transcript handler. That handler needs a [data-result] audio ancestor the merge list does not have, so clicking a play button in the duplicate report did nothing, and on the pages that do have one it lost the bounded stop and the playing state. The selector is now scoped to the transcript controls. Adds a unit regression test on the selector and a Playwright test that clicks the button, waits for the playing state and toggles it off.

## [0.106.6] - 2026-10-16

- fix: Read the speaker page's stored settings from the raw reference record. The detail page read the newest reference's extraction settings through serialize_reference, which never emitted extractionConfig, so a speaker holding references without a matching profile always said 'no stored settings'. The raw record's extraction_config is now read directly, as the v1 API does; regression test seeds a profile-less reference and asserts its parameters render.

## [0.106.5] - 2026-10-16

- docs: Correct documentation drift found in the review. Splits the identification and verification threshold defaults and translates the calibration section to English; fixes the calibration artifact scoring version (2 to 3); drops the inert app.mode from launch examples and documents it as a no-op; states min_speakers is a validated bound, not a clustering floor; removes the shipped TTS line from ui-standard out-of-scope; corrects the sidebar to twelve entries and fills endpoint-reference gaps (gsm-analyze/gsm-enroll, GET /v1/jobs, GET /v1/jobs/{jobId}); documents TTS subprocess isolation and adds /v1/process/enroll to the in-process exceptions; documents the owner-anchored folder-layout keys and the benchmark duration override; updates the enrollment job controls to the per-job routes; and refreshes the Status verified stamps.

## [0.106.4] - 2026-10-16

- docs: Retire superseded session reports and the delivered frontend cleanup plan. The three session audit reports and plan.md are historical records, not open plans; their findings live in ISSUES.md/OPTIMIZATIONS.md and the delivered UI work is recorded in ui-standard.md and api-and-ui.md. SESSION_AUDITS_CLEANUP.md keeps the surviving verification record, and the last Turkish plan (two-speaker-diarization-matching-speed.md) is translated to English.

## [0.106.3] - 2026-10-16

- docs: Add the GUI and implementation refinement plan from the 0.106.1 audit. Records the audit findings that survive 0.104-0.106 (record-name redundancy, duplicated template and router logic, stale i18n keys, decision-gated dead code), what this commit series delivers immediately, and the remaining phases tracked in TODO.md.

## [0.106.2] - 2026-10-16

- docs: Correct the make coverage description and add a failure-reporting rule. CONTRIBUTING no longer claims make coverage runs only unit tests: it names the deterministic integration files in TEST_TARGETS and notes that test_faiss_parity is importorskip-gated. AGENTS scopes the immutable-configuration rule to in-process state so it does not contradict the .gui-local.json operator path, adds rule 8 requiring skipped and failing gates to be reported by name, points at lessons-learned, and reflows the session-start paragraph.

## [0.106.1] - 2026-10-16

- fix: Map cropped reference speech ranges back to original file positions. A tail-positioned analysis window (including the hard-filter tail window) crops the head of a recording, so the speech seconds stored on a reference were stream-relative and playback seeked the wrong position in the original library file. The crop offset is now carried on the preprocessed AudioData and every AudioStream built from it, preserved across the enrollment service's slices (spread-sampling windows add their own window offset, the total-speech budget truncation keeps it), and folded into the recorded speech_segments of all three enrollment paths, so play buttons seek the exact original-file seconds. Proven by regression tests at the preprocessor, all three enrollment flows, and an end-to-end duplicates-card test asserting data-seek reflects the crop.

## [0.106.0] - 2026-10-16

- feat: Re-run finished JSON API jobs from their stored launch configuration. Every durable JSON API launch stores its request values (marked via: api in the job snapshot), and POST /v1/jobs/{jobId}/rerun replays a finished one: the stored payload is re-validated through typed per-endpoint models in sa_app.api.job_configs and every original boundary check (payload validation, source existence, entry resolution, path allowlist, benchmark dataset resolution) runs synchronously before a fresh background job is queued; 202 returns the new job snapshot and the replay reports through its durable result. The operator UI shares the replay machinery (sa_app.api.reruns): its job cards re-run API launches wherever they can replay and take source-enrollment and benchmark launches back into their forms via ?edit=, while upload launches are offered neither action. GSM phone-folder enrollment moved into workflows.run_gsm_enroll and the benchmark entry points share begin_benchmark_job, so a stored configuration cannot drift from the launch parameters.

## [0.105.0] - 2026-10-16

- feat: Play references from their source files instead of retained copies. Every speaker_references row now records the speech ranges it covers (speech_segments, JSON [start, end] second pairs) alongside its source link, captured by all three enrolment paths; spread-sampled windows fold in their offset. The duplicate report, job match tables and speaker detail page stream the original library file through /v1/data-sources/{id}/audio, seeking to the recorded range, and say 'no linked recording' when a reference no longer resolves. The retained-audio copy mechanism is removed: store_reference_audio is a deprecated no-op withheld from the advanced form, /v1/library/recordings and the reference-audio route are gone, and paths.enrollment only holds audio copied by older versions (purge still erases it, the library source still resolves it). Resolves the TODO items on the store default and merge-time audio fate.

## [0.104.1] - 2026-10-16

- maint: Extract per-kind UI job launchers. The analyze, enroll and benchmark forms and the re-run endpoint queue their job through one launcher per kind, keeping the kind, phase, job class, progress text and background call in a single place so a form submit and a stored-config re-run cannot drift apart.

## [0.104.0] - 2026-10-16

- feat: Label prefilled edit forms with the job they came from. Analyze, enroll and benchmark forms opened through ?edit={jobId} render a notice naming the source job, linking to it and offering a fresh-form escape, so a prefilled form is never mistaken for a new one.

## [0.103.9] - 2026-10-16

- docs: Align the scoring-version documentation with the 0.99.0 calibration bump. calibration.SCORING_VERSION was raised to 3 when S-norm cohort normalization changed the calibration scope, so both counters now read 3; similarity-and-search.md still documented the calibration artifact as scoringVersion 2. State the aligned value, note that pre-0.99.0 artifacts carry 2 and are re-calibrated, refresh the verification stamp, and remove the resolved entry from docs/plans/issues.md per its same-commit removal policy.

## [0.103.8] - 2026-10-16

- docs: Unify the interpreter wording across the contributor and plans guides. CONTRIBUTING.md now states one interpreter policy (make resolves the venv; raw commands name it), uses make targets in the pre-commit checklist, and completes the Windows equivalents with the ruff format check. docs/plans/README.md links the root ISSUES.md and OPTIMIZATIONS.md and disambiguates them from docs/plans/issues.md.

## [0.103.7] - 2026-10-16

- docs: Index the remaining plan files and correct the two-speaker plan status. Add plan.md and two-speaker-diarization-matching-speed.md to the plans README with their delivered/open states, and replace the two-speaker plan's stale 'code not yet changed' note with the actual delivery status: phases 0-3 and the C2/C3/C5 speedups landed in 0.98.0-0.99.0, the forced two-cluster rerun was redesigned around embedding-validated refinement, and the remaining ablation and C4/C6 items stay tracked in TODO.md.

## [0.103.6] - 2026-10-16

- maint: Finish the frontend plan's residual dead CSS and playback logging cleanup. Remove the dead .benchmark-detail-card pre rule (no template uses the class) and log the two silently swallowed candidate-audio play() rejections, matching the handlers fixed in 0.99.3. The inert hx-confirm attributes on plain POST forms stay: test_ui_shell uses them as the destructive-action confirmation marker. Only static assets changed, so the coverage baseline is untouched.

## [0.103.5] - 2026-10-16

- maint: Resolve the make interpreter venv-first instead of bare python. Mirror the .githooks find_python policy in the Makefile (PYTHON override, then .venv, then python3/python) so make targets work in a non-activated shell, add a version-check target, and point the agent guide's session start at it.

## [0.103.4] - 2026-10-16

- docs: Add HTMX load-trigger and SSE fallback lessons to lessons-learned. Document the root cause of the frozen enrollment job card: htmx 2.0.4 fires 'load' triggers only for never-initialized nodes (firstInitCompleted guard), so the polling fallback armed via htmx.process after a swap was a silent no-op; interval triggers re-arm on each swapped card. Capture the debugging lessons: degradation paths need workloads spanning several degradation cycles, Starlette TestClient stalls SSE streams (harness artifact, not a repro), and verify streaming against the real server stack.

## [0.103.3] - 2026-10-16

- docs: Relocate the session audit reports under docs/plans with a verification record. Move s1r/s2r/s3r into docs/plans as historical session records, index them in the plans README, and add SESSION_AUDITS_CLEANUP.md recording the 2026-10-16 re-verification of every Session 1-3 finding against 0.103.2: all fixes are present in code (landed in 0.97.3 and later) and the unit suite passes 899 tests, so no code changes were needed.

## [0.103.2] - 2026-10-15

- fix: Keep the job card polling after the SSE fallback's first swap. The polling fallback armed hx-trigger load delay:1s, but htmx fires a load trigger only for nodes it has never initialized, and every card swapped in by a poll response is initialized by that very swap. A dropped event stream (for example the 600-iteration cap on a long enrollment run) therefore polled at most once and froze the card at its last state until a manual reload, which is exactly the reported enroll card stuck at 0/49 that only showed the completed result after refreshing. The fallback now arms every 1s, which re-arms on each swapped card and stops itself when the terminal card, or a healthy stream on a fresh card, takes over. Regression guard test_job_progress_polling_fallback_keeps_updating_a_slow_job, which freezes at the old behaviour.

## [0.103.1] - 2026-10-15

- fix: Retain reference audio in owner-folder and recording enrollment. enrollment.store_reference_audio was honored only by the plain enroll() path, so speakers enrolled through owner-folder data sources or multi-speaker recording registration never got retained audio and the catalog's duplicate report (and analysis match candidates) showed no play control for them. The retained-audio copy now lives in one shared helper that every enrollment path calls, writing the same hashed per-speaker store layout.

## [0.103.0] - 2026-10-15

- feat: Store UI job run configs with re-run and edit-to-rerun. Analyze, enroll and benchmark jobs launched from the operator forms persist their normalized launch configuration in the durable job snapshot. Finished jobs offer re-run (POST /ui/jobs/{id}/rerun) and an edit link that reopens the originating form pre-filled; the stored payload is re-validated through typed Pydantic models before relaunch.

## [0.102.0] - 2026-10-15

- feat: Support concurrent jobs with a catalog-writer slot and a warm-worker pool. JobManager becomes a multi-slot registry: one catalog writer (benchmark or enrollment) runs alongside up to api.max_concurrent_jobs shared one-shot jobs (analysis, TTS, STT), executed in parallel by a bounded pool of api.inference_workers warm inference children. Catalog mutations (merge, auto-merge, delete, purge, reference removal, index rebuild) are gated through the new CatalogGate: refused with 409 CATALOG_BUSY while an enrollment runs, and with 409 BENCHMARK_ACTIVE while a benchmark runs unless the request carries acceptBenchmarkRisk, which pauses the benchmark at its next checkpoint, applies the mutation and resumes it automatically. New endpoints GET /v1/jobs/active/all and POST /v1/jobs/{jobId}/pause|resume|stop; the legacy single-job surface keeps its shape. One-shot saturation maps to 429 TOO_MANY_JOBS. New unit tests cover the class matrix, the pause-mutate-resume handshake, pool bounds and the API surface; the decision record lives in docs/plans/multi-job-scheduling.md. Coverage 84.25% (gate floor 72%).

## [0.101.28] - 2026-10-15

- docs: Mark the S1-R4 STT dtype split as a documented tradeoff. The fp16-on-CUDA / fp32-on-CPU dtype split in NoisyWhisperTurkishEngine is the standard per-device choice and the divergence is inherent to differing hardware, matching S1-3's documented non-reproducibility; the ISSUES.md header now carries the disposition. No code change.

## [0.101.27] - 2026-10-15

- docs: Document threshold precedence, STT determinism and remaining findings. configuration.md gains a Similarity threshold precedence section (the headline similarity_threshold binds cosine only; other metrics read their metric_profiles entry - S1-5, inheritance rejected because it would silently move the hybrid default from 0.82 to 0.7). speech-to-text.md gains a Determinism section stating transcripts are not bit-reproducible under ctranslate2 thread-parallel inference (S1-3). ISSUES.md closes the scan log: S1-7 and S1-8 fixed, S1-3 and S1-5 documented, S1-6 deferred as environmental, S1-9 deferred to Session 3, S1-10 informational. Refreshed Status verified stamps on the touched reference documents.

## [0.101.26] - 2026-10-15

- fix: Silence the faiss loader fallback chatter on import. faiss.loader logs every instruction-set fallback it tries (AVX512, AVX2, SVE) at INFO, including ModuleNotFoundError reprs when the optimized extension is missing from the wheel, so the noise landed in the API log on every worker boot. The backend now silences the faiss.loader logger around its lazy import; the fallback itself is expected behaviour and keeps working. Regression guard test_faiss_import_silences_loader_chatter.

## [0.101.25] - 2026-10-15

- fix: Report the client filename in upload analysis payloads. Uploads land in a NamedTemporaryFile, so /v1/process and /v1/emotion answered with file: tmpXXXX.wav and clients could not correlate a response with their input by name. The endpoints forward the uploaded filename and run_operation reports it for the process and emotion payloads in both inline and subprocess executors. Regression guard test_upload_payloads_report_client_filename_not_temp_name.

## [0.101.24] - 2026-10-15

- fix: Make the native file dialog single-flight. The Tk folder dialog blocks its threadpool worker until the user closes it, so concurrent select-path calls could starve every sync endpoint. The dialog is now guarded by a non-blocking lock: a request while another dialog is open answers 409 immediately, and the lock is released when the dialog closes. Regression guards test_second_dialog_request_fails_fast_while_one_is_open, test_dialog_lock_is_released_after_the_dialog_closes and test_select_path_endpoint_answers_409_while_a_dialog_is_open.

## [0.101.23] - 2026-10-15

- fix: Checkpoint the recording enrollment job between personas. The enrollment/recording job was controllable but never checkpointed, so stop merely marked the job cancelled while enrollment ran to completion. enroll_recording gained a progress_cb invoked at every persona boundary, wired to handle.checkpoint; pause holds between speakers and stop aborts at the boundary with 409 JOB_CANCELLED. Regression guards test_enroll_recording_reports_progress_and_stops_at_persona_boundary and test_enroll_recording_reports_progress_without_callback_behaving.

## [0.101.22] - 2026-10-15

- fix: Validate the smoke benchmark metric before profiling. run_builtin_smoke_benchmark assigned the metric override without validation, so an unknown value escaped as a bare KeyError (HTTP 500) with the job handle never failed. The metric is now checked against the supported set and override failures fail the job and answer 422. Regression guards test_builtin_smoke_rejects_unknown_metric_with_422 and test_builtin_smoke_accepts_every_supported_metric.

## [0.101.21] - 2026-10-14

- maint: Apply ruff format to the recent fix files. Formatting-only pass over the files touched by the Session 2 fixes: ruff check passed but ruff format wanted different line wrapping. No behavior change.

## [0.101.20] - 2026-10-14

- docs: Document the WebSocket token-in-query tradeoff. The ?token= query parameter on /v1/stream is a deliberate browser-compatibility tradeoff: browsers cannot set headers on a WebSocket handshake. The documentation now states that query strings reach access and proxy logs, that logs must be treated as secret when auth is on, and that non-browser clients should send the Authorization header. Closes the last open S2-15 finding as a documented tradeoff.

## [0.101.19] - 2026-10-14

- fix: Answer 404 for unknown data sources on every router. An unknown data-source id answered 404 on the data-source router but 422 on the analysis and enrollment routers. KeyError from the registry lookup now maps to 404 'Data source is unavailable' in /v1/data-sources/{id}/process, /v1/data-sources/{id}/enroll and the JSON /v1/analysis/batch path. Regression guard test_unknown_source_id_is_404_across_routers.

## [0.101.18] - 2026-10-14

- fix: Keep readiness failures out of the auth-exempt response body. /ready returned str(exc) to unauthenticated clients, leaking paths and driver details. The failure is now logged server-side and the 503 answers with a generic detail. Regression guard test_ready_does_not_leak_exception_text.

## [0.101.17] - 2026-10-14

- fix: Resolve enrollment services inside the threadpool worker. The async enroll endpoints called current_services() on the event loop, so the first request blocked every other request for the duration of the model load. Services now resolve inside the run_in_threadpool call in /v1/enrollment, /v1/enrollment/batch and /v1/enrollment/recording. Regression guard test_async_enrollment_resolves_services_off_the_event_loop.

## [0.101.16] - 2026-10-14

- fix: Write GSM analysis CSVs under paths.reports with per-run names. The gsm-analyze default CSV was the CWD-relative fixed path reports/gsm-analysis.csv, so the location depended on where the server was started and concurrent analyses overwrote each other. The default now lands under the new paths.reports setting as gsm-analysis-<timestamp>-<id>.csv. Regression guard test_gsm_analyze_default_csv_is_unique_under_paths_reports.

## [0.101.15] - 2026-10-14

- fix: Prune finished jobs to a retention cap. jobs.db kept every finished job forever. JobStore now deletes the oldest completed/failed/cancelled rows beyond api.job_history_retention (default 500, 0 keeps everything) whenever a job finishes and at startup; running and paused rows are never touched. Documented in docs/interface/api-and-ui.md. Regression guard test_job_store_prunes_oldest_finished_jobs_beyond_retention.

## [0.101.14] - 2026-10-14

- fix: Bound the decision audit tail read to a growing window. DecisionAuditLog.tail() loaded the whole audit file into memory per request. It now reads a 256 KiB tail window, drops a line cut by the seek, and doubles the window only when it held fewer records than requested. Regression guards test_tail_reads_a_bounded_window_not_the_whole_file and test_tail_drops_a_line_cut_by_the_window_boundary.

## [0.101.13] - 2026-10-14

- fix: Map storage-level OSErrors to 503 instead of 422. Every OSError reached clients as 422, presenting server-side faults (disk full, read-only filesystem, fd exhaustion, broken permissions) as client errors. The handler now splits on errno: storage faults answer 503 SERVICE_UNAVAILABLE, path-shape errors stay 422. Regression guard test_storage_os_errors_map_to_503_and_path_errors_to_422. Also closes the Accept-Ranges finding: the Starlette upgrade made FileResponse serve real 206/Content-Range responses (verified live).

## [0.101.12] - 2026-10-14

- fix: Take the instance claim exclusively instead of check-then-write. InstanceGuard.acquire() read the claim owner and then overwrote the file, so two processes starting at the same moment could both believe they owned the data directory. The claim is now an O_EXCL create (exactly one starter wins) and reclaiming a stale claim goes through an atomic replace plus a confirming re-read; the loser refuses startup with the winner's claim intact. Regression guard test_guard_loses_cleanly_when_another_starter_wins_the_reclaim.

## [0.101.11] - 2026-10-14

- fix: Reap the inference child on timeout kill. _WarmWorker.kill() sent SIGKILL without waiting, so a timed-out worker lingered as a zombie whenever the pool had already moved to a replacement. kill() now waits for the child; regression guard test_kill_reaps_the_child_process.

## [0.101.10] - 2026-10-14

- fix: Harden benchmark warmup, progress and disabled-source checks. The benchmark warmup crashed the whole run when the first manifest row was a bad file (now falls through to the next row); a known row with no detected speaker skipped progress reporting and the job checkpoint (now ticks progress before continuing); resolve_process_source still accepted paths under a disabled folder source (now rejected like every other disabled-source path). Regression guards test_benchmark_warmup_survives_a_bad_first_row, test_known_row_without_detected_speaker_still_reports_progress and test_source_resolution_rejects_disabled_folder_source.

## [0.101.9] - 2026-10-14

- fix: Cover l2_transform and duration saturation in the calibration fingerprint. calibration_scope omitted the search l2_transform and duration_saturation_seconds settings, and the engine overwrote duration_saturation_seconds only after the fingerprint check, so thresholds calibrated under one score-scale regime survived a change of the other. Both fields now reach the fingerprint and the normalization runs before apply_calibration; deployments recalibrate once via scripts/calibrate_threshold.py (documented in backup-and-restore.md). Regression guards test_calibration_scope_tracks_score_scale_settings and test_engine_checks_calibration_after_saturation_normalization.

## [0.101.8] - 2026-10-14

- fix: Stop the VAD leveller from attenuating quiet speech. vad_levelled_copy could apply a gain below 1.0 when a loud transient pushed the peak above the ceiling, making already-quiet speech quieter. The gain is now floored at 1.0 and transients are peak-limited by the clip; regression guard test_vad_levelled_copy_never_attenuates_quiet_signal_with_loud_transient.

## [0.101.7] - 2026-10-14

- fix: Route the enrollment multi-stream fallback through mono_merge. When a multi-stream file arrived without an explicit channel_index, enrollment fell back to a plain channel mean, ignoring a configured energy_select merge. AudioPreprocessor gained merged_stream() shared by streams() and the enrollment fallback so both stages hear the same mixture; regression guard test_enrollment_fallback_honors_configured_mono_merge.

## [0.101.6] - 2026-10-14

- fix: Key the enrollment file cache by channel too. The per-enrollment cache keyed only by path, so a stereo file listed twice with different channel_indexes embedded the first channel for both entries. The cache key is now (path, channel_index); regression guard test_enrollment_cache_separates_channels_of_the_same_file.

## [0.101.5] - 2026-10-14

- docs: Surface binding standards and operational invariants in the agent guide. Add a Consult-before-editing section (binding ui-standard first), elevate the immutable-config, thread-safe-cache, subprocess-inference and boundary-validation invariants from lessons-learned into Design constraints, require the Status verified stamp on doc updates, clarify rule 6 test co-location, document the per-file coverage guard policy, and add make test-unit so the deterministic suite has an honestly labeled target.

## [0.101.4] - 2026-10-14

- fix: Verify the Antalia-2 Mini model cache and register it in the manifest. Completes 0.101.0: the antalia_mini entry was missing from the tracked models/model-manifest.json, and the engine was the only one that never verified its downloaded weights. A local tts.model_directory in the shared layout is now checksum-verified against the generated manifest at load time, so a partial or damaged download fails with an actionable ModelUnavailableError instead of an opaque package failure. The two rejection tests fail on the pre-fix code (verified by reverting the engine change); coverage of sa_tts rises to 96.5% with the new branches exercised.

## [0.101.3] - 2026-10-14

- fix: Scope the catalog live-search triggers per control. htmx resolves a from: selector to a single element, so the bare 'find input' in the catalog toolbar resolved to the search box only and toggling the includeInactive checkbox never re-queried the table until the operator typed. Each trigger clause is now scoped to its own control: typing stays debounced on the query box and the checkbox toggles immediately through its own change clause. Regression guard: test_catalog_live_search_trigger_covers_the_inactive_checkbox. The other three S2-12 items (redirect guard, checkbox derivation, SSE live progress) were verified fixed by later feature work and are marked accordingly in ISSUES.md. Coverage docs regenerated; totals unchanged (83.7% branch-aware).

## [0.101.2] - 2026-10-14

- docs: Shorten rules 6 and 7 in the agent guide. Condense the 'Prove it runs' and 'Keep coverage honest' behavioral rules to their essential requirements; the per-file guard path remains referenced in the Verification section.

## [0.101.1] - 2026-10-14

- docs: Condense the versioning and verification guidance in the agent guide. Trim AGENTS.md: shorten the versioning section by deferring enforcement details to the bump tool and CONTRIBUTING.md, condense the Verification venv note, and drop a stray blank line. No rules were removed.

## [0.101.0] - 2026-10-14

- feat: Add Turkish text-to-speech with Antalia-2 Mini. The optional antalia-mini backend runs behind the shared supervised inference executor, so a native crash cannot take the API worker down; POST /v1/synthesize and a standalone /ui/tts screen turn Turkish text into a single synthetic voice with labelled attribution. Ships typed tts configuration (disabled by default and outside the full extra), the sa_tts engine/service/factory, pinned immutable model revision, retention-bounded local artifacts, a visible synthetic-speech disclosure, and unit plus API tests; the served plan was retired into docs/engines/text-to-speech.md.

## [0.100.1] - 2026-10-14

- docs: Track the remaining coverage gap in the task list. Only sa_speaker/embedding/redimnet2.py and the known-dead sa_stt/types.py still have no covered line; the redimnet2 backend imports torch lazily and is therefore reachable only from tests/integration. Recorded as a Maintenance item so the last PRE_EXISTING_GAPS entry has an owner.

## [0.100.0] - 2026-10-14

- feat: Add owner-anchored folder layout for mixed recordings. A new folderLayout value, owner, treats the first-level folder as the speaker identity while separating the other parties inside each recording. Every recording is diarized, persona voiceprints are clustered across the folder at enrollment.owner_cluster_similarity, and the cluster present in the most recordings is attributed to the owner; every other cluster is reported as a skipped persona instead of contaminating the profile. Without a diarizer the whole recording is enrolled with a warning, and a folder below the speech minimum is skipped. The preview endpoint accepts layout=owner, the source forms offer it, and the enrollment run records per-folder warnings, used recordings and skips. Adds tests/unit/test_owner_enrollment.py plus layout tests; trims owner.py and three already-covered entries from the coverage guard allowlist.

## [0.99.6] - 2026-10-14

- docs: Require tests and coverage discipline from agent work. AGENTS.md behavioral rule 6 now requires a deterministic test with every behavior change and a regression test for bug fixes, and the new rule 7 requires make coverage after touching src/ and forbids silent coverage regressions. The design constraints point at tests/unit/test_architecture_boundaries.py as the place to encode new layering rules, and the Verification section now uses the platform-neutral make targets instead of Windows-only interpreter paths.

## [0.99.5] - 2026-10-14

- test: Gate source coverage per file so new modules cannot ship untested. tests/unit/test_coverage_completeness.py turns coverage.json into a gate: every module under src/ must appear in the report, and a measured module must have at least one covered line. The tests skip when no coverage.json exists, so a plain pytest tests/unit on a fresh clone still passes. PRE_EXISTING_GAPS records today's uncovered modules (benchmark/two_speaker, diarization/refine, cohort, embedding/redimnet2, stt/types and the in-progress enrollment/owner) so the set can only shrink, and a third test fails when an entry gains coverage. The Quality and Coverage workflows both write coverage.json, so the gate is active in CI.

## [0.99.4] - 2026-10-12

- fix: Improve UI styling, typography scale, and contextual section eyebrows. Replace duplicate section eyebrow headings with distinct category labels across benchmark, catalog, and speaker views, add status palette CSS variables with complete dark theme overrides, normalize chip padding and rem typography, and add text overflow ellipsis protection to compact badges and slot notes.

## [0.99.3] - 2026-10-12

- fix: Eliminate duplicate confirmation prompt and handle playback rejections. Remove duplicate onsubmit handler on HTMX-managed source deletion, reset active player state and log warnings when audio play fails or is blocked by browser policies, and add required constraint to speaker rename input.

## [0.99.2] - 2026-10-12

- maint: Clean up dead CSS selectors and document UI audit plan. Remove unused .placeholder-card and .benchmark-detail-card CSS classes, retain verified destructive form confirmations, and document the frontend cleanup and optimization plan in docs/plans/plan.md.

## [0.99.1] - 2026-10-10

- fix: Fix UI duplicate IDs, destructive form confirmations, and theme styles. Conditionally render ui-strings only for HTMX swaps, add native submit and onsubmit confirmation guards to irreversible catalog and speaker actions, and define button.danger, status-warning, and accessible decision badge styles.

## [0.99.0] - 2026-10-10

- feat: Implement multi-speaker refinement, S-norm cohort normalization, and batched query embedding. Add cluster pruning and adjacent segment merging to eliminate spurious diarization splits, implement S-norm cohort normalization in sa_speaker, batch window embedding across all tracks in a single inference call, and add two-speaker evaluation suite.

## [0.98.1] - 2026-10-10

- fix: Optimize candidate rerank matrices and diarization intersection. Precompute speaker reference matrices and SimHash codes during catalog updates to eliminate repeated per-candidate stacking, and optimize intersect_diarization to O(N+M) two-pointer sweep.

## [0.98.0] - 2026-10-10

- feat: Enhance speaker diarization robustness, track recovery, and duplicate resolution. Add configurable diarization min_duration_on/off parameters, implement short speech turn stitching fallback, protect multi-track analysis from crashing on short turns with INSUFFICIENT_SPEECH, and resolve duplicate track match ambiguity.

## [0.97.6] - 2026-10-10

- docs: Add two-speaker diarization matching and speed improvement plan. Document the comprehensive root-cause analysis, decision gates, phased execution strategy, and verification plan for 2-speaker call-center identification under docs/plans.

## [0.97.5] - 2026-10-09

- test: Keep the single-sample VAD test off the optional vad extra. test_silero_vad_single_sample_audio_diagnostics constructed the real SileroVoiceActivityDetector and reached _timestamps, which imports torch and silero_vad at call time. Environments installed without the 'vad' extra (CI installs only .[dev]) raised ModelUnavailableError, so the unit gate failed. Stub _timestamps on the instance, matching the established pattern in test_silero_vad.py: the single-sample leveling and diagnostics path stays covered deterministically without optional runtimes or model weights.

## [0.97.4] - 2026-10-09

- test: Point the slow model load patch at the benchmark module. The test monkeypatched create_services on sa_app.api.app, but /v1/benchmarks/run resolves it in the sa_app.api.benchmark_runs namespace, so the intended 0.5 s service-load delay never applied: the smoke job finished in ~80 ms and the 50 ms progress poll could miss it entirely, failing make quality intermittently. Patch benchmark_runs so the job stays visible for the whole slow load.

## [0.97.3] - 2026-10-09

- fix: Fix static analysis bugs, security vulnerabilities, and pipeline redundancies. Resolve Session 2 static scan findings (C-1..C-4, M-1..M-7, L-1..L-6) and Session 1 Re-Check concurrency/crash issues. Apply Session 3 pipeline optimizations: unified single-pass diarization/emotion pipeline in /v1/process, native batched embedder inference, zero-disk in-memory WebSocket telephony streaming, and precomputed Simhash codes with lookup-table byte popcount.

## [0.97.2] - 2026-10-08

- test: Add targeted test cases for parallel execution and edge cases. Add test_parallel_edge_cases covering JobHandle multi-threading, bounds clamping, SubprocessExecutor timeout recycling, multi-thread IPC serialization, batch enrollment edge cases, and single-sample audio diagnostics.

## [0.97.1] - 2026-10-08

- maint: Rename the distribution and console script to the SesAtlas brand. The distribution becomes sesatlas-poc and the console script becomes sesatlas, retiring the pre-engine-split speaker-recognition-poc name and the speaker-recognition entry point. The Docker image tag, the CLI prog, and every documented command follow. Conceptual uses of the old name (the engine-threshold note in the VAD doc, the installer's model-set comment) and historical changelog entries keep their wording.

## [0.97.0] - 2026-10-08

- feat: Refuse commits that do not stage a version bump. A new pre-commit hook runs scripts/bump_version.py check --staged, validating that the staged tree carries synchronized version files greater than HEAD's version, so a repeated or forgotten version bump is caught locally instead of only in CI. Merge commits are skipped; amend/fixup!/revert commits can bypass with git commit --no-verify. Unit tests cover each staged-version branch.

## [0.96.0] - 2026-10-08

- feat: Regenerate the coverage report when tests or source change. A path-filtered Coverage workflow reruns the suite with coverage on commits that touch the tests or the source under test and uploads the refreshed docs/operations coverage pages as an artifact. scripts/render_coverage_report.py renders COVERAGE.md and COVERAGE.html from coverage.json (packages, directories and files worst-first, same bands as the coverage summary), and make coverage now regenerates them using the CI test targets so local and CI snapshots share one baseline.

## [0.95.13] - 2026-10-08

- docs: Document that failed authentication counts against the rate limit. The middleware reordering made the limiter wrap the bearer check; state the security-relevant consequence in the API reference so operators know 401 responses consume per-IP slots.

## [0.95.12] - 2026-10-08

- fix: Hold the search lock across candidate rerank. The search rerank loop read the profile and reference maps after the candidate-selection lock was released, so a concurrent enrollment rebuild could swap the maps mid-rerank and silently drop an enrolled speaker from the results. The rerank now runs under the backend lock, which moved to the shared base class. Regression guard: test_search_rerank_is_atomic_with_a_concurrent_rebuild.

## [0.95.11] - 2026-10-08

- test: Isolate the decision audit log per test run. demo_config never remapped paths.decision_audit, so every test appended to the shared data/audit/decisions.jsonl and the audit-trail assertions intermittently read records from other tests (for example CAT_A instead of AUDIT_A). The fixture now points the log at the per-test tmp_path.

## [0.95.10] - 2026-10-08

- fix: Make the service lease atomic with the runtime lookup. ServiceState.lease() read the runtime outside the lock and incremented the active-lease count inside it, so a config apply landing in that window saw zero active leases and closed the runtime the request was about to use. The lookup and the increment now happen under one hold of the reentrant lock. Regression guard: test_lease_registers_before_apply_can_close_the_runtime.

## [0.95.9] - 2026-10-08

- fix: Keep the stream emotion worker alive after unexpected errors. The /v1/stream emotion worker caught only SpeakerRecognitionError and ValueError; any other exception killed the task, its windows never received task_done(), and the next process command blocked forever on emotion_queue.join() with no error frame and no close. The worker now reports any exception and keeps serving. Regression guard: test_stream_survives_an_emotion_worker_failure.

## [0.95.8] - 2026-10-08

- fix: Clean up earlier uploads when a later one is rejected. The /v1/enrollment endpoint saved every multipart upload before entering its try/finally, so an oversized or aborted Nth file leaked the temp files already written for uploads 1..N-1. Uploads are now saved inside the try so the finally unlinks them. Regression guard: test_enrollment_cleans_uploads_when_a_later_file_is_rejected.

## [0.95.7] - 2026-10-08

- fix: Rate-limit failed bearer authentication. Starlette runs the last-registered middleware outermost, and the bearer check was registered outside the rate limiter, so 401 responses never consumed rate-limit slots and token guessing ran unthrottled in the hardened auth-plus-limiter profile. The limiter is now registered around the auth middleware. Regression guard: test_failed_auth_is_rate_limited.

## [0.95.6] - 2026-10-08

- fix: Close the transcript column inside its template guard. job_detail.html emitted the result-transcript closing div outside the {% if transcript %} block, so every identify/verify/process/emotion result shipped a stray </div> that broke the job card and page grid in browsers. The closing tag now sits inside the guard. Regression guard: test_job_detail_without_transcript_keeps_divs_balanced.

## [0.95.5] - 2026-10-08

- fix: Derive GSM split recording ids from the phone folder. register_gsm_recordings_split keyed the recording_id on the file's immediate parent, which for nested exports is the shared container directory; per-folder counters like raw_wav_files/0001.wav then collided across phone numbers and the persona resolver merged two callers into one speaker. The id now derives from the phone-number folder. Regression guard: test_register_gsm_recordings_split_ids_nested_recordings_by_phone.

## [0.95.4] - 2026-10-08

- fix: Escape the unknown-speaker notice served as raw HTML. The reference-audio route interpolates the user-controlled speaker_id into a raw HTMLResponse that bypasses Jinja autoescape; escape both the notice and the page-level exception detail so reflected markup cannot execute. Regression guard: test_reference_audio_route_escapes_unknown_speaker_ids.

## [0.95.3] - 2026-10-08

- docs: Record the 2026-10-08 full bug scan. Save the verified backend/frontend findings, severities and fix order as docs/operations/bug-scan-2026-10-08.md and open ISSUES.md Session 2 entries for each finding.

## [0.95.2] - 2026-10-07

- docs: Document the enrollment inference-isolation residual risk. M4 follow-up: the subprocess inference isolation covers the analysis endpoints only. The API reference, the architecture section and the known-limitations registry now state explicitly that /v1/enrollment, /v1/enrollment/recording, the GSM enrollment endpoints, the WebSocket emotion branch and the live stream still run VAD + embedding in the API process, so a native crash there takes the worker down; routing them through the executor is tracked as a TODO item.

## [0.95.1] - 2026-10-07

- fix: Detect catalog corruption at startup and document backup/restore. A damaged speakers.db now fails at startup as a typed DatabaseCorruptionError whose message names the database path, a best-effort PRAGMA integrity_check verdict and the restore steps, instead of a raw sqlite3.DatabaseError traceback (locks and permissions keep their own errors). docs/operations/backup-and-restore.md adds the runbook the biometric catalog was missing: an artifact inventory with restore semantics, consistent stopped-instance and hot .backup procedures, the restore path including index rebuild via scripts/rebuild_index.py, corruption detection and a symptom-cause-action troubleshooting table.

## [0.95.0] - 2026-10-07

- feat: Make STT decoding configurable, bound transcript retention, stop path disclosure. The faster_whisper provider now reads stt.language, stt.beam_size and stt.condition_on_previous_text instead of the previous hard-coded tr/5/True (the other providers are Turkish-locked; their decoding is fixed by the model). Transcript retention is bounded: stt.retention_days (default 30) makes each run sweep date folders older than the limit before writing its own artifacts. The /v1/transcribe response now returns artifact paths relative to stt.output_directory instead of the server's absolute paths.

## [0.94.1] - 2026-10-07

- fix: Warn on the shadowed cosine profile and guard calibration artifacts. Tuning metric_profiles.cosine has no effect (cosine reads the top-level similarity_threshold/min_top1_top2_margin), so a config that explicitly tries it now warns at load time instead of silently dropping the change — for both identification and verification. apply_calibration no longer dies with a raw KeyError/JSONDecodeError on a malformed artifact: it raises an actionable SearchIndexMismatchError naming the path and reason, and every threshold override it applies is logged (calibration_override) so the YAML-to-calibrated change is visible.

## [0.94.0] - 2026-10-07

- feat: Persist identity decisions in a durable audit trail. verify, identify and single-file process now append one JSON line per decision under paths.decision_audit (data/audit/decisions.jsonl): timestamp, request id, operation, uploaded file name, matched speaker, decision, score, threshold and metric — no audio, embeddings or paths. GET /v1/audit/decisions reads the newest records back, api.decision_audit toggles recording without a restart, and a failed audit write never fails the decision itself. This closes the gap where decisions were reconstructable only from ephemeral server logs.

## [0.93.0] - 2026-10-07

- feat: Add the speaker erasure workflow. A right-to-be-forged request can now be fulfilled end to end: POST /v1/speakers/{id}/purge (or the 'purge permanently' button on a soft-deleted speaker's detail page) hard-deletes the speaker row with its profiles, references, sample metadata, sub-centers and run-history rows, removes the retained reference-audio tree and rebuilds the search index. The purge is irreversible, works on active and soft-deleted speakers, and its response summarizes what was removed so the erasure can be recorded. The intended operator sequence is soft delete, review, purge.

## [0.92.1] - 2026-10-07

- fix: Align schema defaults with base.yaml, repair model comparison keys, harden the docker profile. Three default repairs. (1) audio.max_duration_seconds schema default 25->300 matches the shipped base.yaml policy and stops bare AudioConfig users from hitting a restrictive 25s reject at enrollment scope; emotion.enabled defaults to true, fixing the only section whose code default contradicted base.yaml; the permissive min-file gates stay and are now documented as deliberate (pinned by test_audio_model_defaults_are_conservative). (2) compare_models passed embedding.model='default', which the campplus/ecapa embedders reject, so the builtin model comparison crashed before running; it now selects the canonical variants 3dspeaker_16k / speechbrain_voxceleb. (3) application-docker.yaml turns on bearer auth (fail closed: unset SESATLAS_API_TOKEN answers 401, health endpoints exempt) and a 100 req/min per-client rate limit, keeping base.yaml local-first; the faiss nlist/nprobe field descriptions now carry the sqrt(N) scaling rule.

## [0.92.0] - 2026-10-07

- feat: Calibrate the default verification thresholds on Turkish trials. scripts/calibrate_threshold.py at a 1% target FAR on VoxForge Turkish trials (312 same / 320 different pairs, campplus_3dspeaker_16k, EER 0.32%) replaces the guessed verification defaults: cosine 0.70->0.54, l2 0.613->0.52, hamming 0.70->0.685, hybrid 0.82->0.73 (measured FAR 0.63%, FRR 0%, hamming FRR 2.2%); the old 0.70 sat above the EER point and rejected valid pairs. Identification thresholds deliberately stay at the catalog-scale operating point: a 40-speaker benchmark sweep showed the calibrated hybrid 0.73 triples the false-identification rate (8.5%->15.1%) for +1.8pp known recall and the curve is flat 0.80-0.82, so pairwise calibration does not transfer to open-set search. Provenance and the telephony-domain caveat are documented in identification-and-verification.md.

## [0.91.9] - 2026-10-07

- fix: Fix the model-installing Docker build and the benchmark manifest paths. The Dockerfile now copies scripts/model_catalog.py next to download_models.py, so INSTALL_MODELS=true builds no longer die with ModuleNotFoundError; a simulated image-script layout verified both the failure and the fix. The make benchmark targets and the configuration docs point at the tracked data/manifests/test.example.csv instead of the untracked test.csv, so a fresh clone works, and the empty 'Portability and maintenance' section was removed from known-limitations.

## [0.91.8] - 2026-10-07

- fix: Enforce the single-process architecture with an instance lease. create_app now claims an api-instance.json lease next to the job store and a second process against the same data directory refuses to start with remediation options, instead of silently reaping the live instance's running jobs and doubling the warm inference pool. The lease is released on graceful shutdown, reclaimed from a dead owner, and durable job rows record their writer pid so fail_orphans spares rows owned by a still-live process.

## [0.91.7] - 2026-10-07

- fix: Close the websocket auth gap and bound the playback store. HTTP middleware never runs for websockets, so /v1/stream now applies the bearer policy itself (Authorization header or ?token= query parameter, close code 4401) and counts each connection against the per-IP rate limit (close code 4429). The playback store is bounded by the new api.playback_max_entries (default 64) with lazy expiry sweeps, the bearer comparison tolerates non-ASCII input instead of answering 500, X-Request-ID values are sanitized before entering logs and audit events, and the rate limiter reports the correct remaining Retry-After instead of window-plus-age.

## [0.91.6] - 2026-10-07

- fix: Surface centroid re-enrollment replaces and honor the rebuild flag. Centroid aggregation replaces the stored voiceprint with the current run's audio; the enrollment result now warns how many previously stored samples stopped contributing instead of dropping them silently. The centroid path also honors rebuild_index=False so batch enrollment rebuilds the search index once at the end instead of once per speaker.

## [0.91.5] - 2026-10-07

- fix: Isolate the worker protocol channel and map every domain error. The inference worker now duplicates the protocol pipe onto a private handle and reroutes fd 1 to stderr, so third-party prints (funasr et al.) can never corrupt the newline-JSON protocol (ISSUES S1-1); boot failures report their typed error through the protocol instead of dying as INFERENCE_CRASH (S1-4). The executor's domain-error map is built from every SpeakerRecognitionError subclass and restores typed attributes, so unmapped errors no longer wrap as crashes that recycle a healthy worker (S1-2).

## [0.91.4] - 2026-10-04

- fix: Hand durable job ownership to the worker thread. Async endpoints begin jobs on the event-loop thread while run_in_threadpool workers and background tasks run the heavy work elsewhere, so a worker that died mid-job left the single slot wedged behind JOB_BUSY: the wedge watch still saw the alive event-loop owner. JobHandle.claim_ownership moves the watched owner to the executing thread (a no-op when already owned), and the analysis batch, the UI background workers and the enrollment threadpool dispatches claim it at entry. Tests cover the same-thread no-op, release after the claimed worker dies, and JOB_BUSY while it lives.

## [0.91.3] - 2026-10-04

- test: Parallel-execution verification tests and the session issue log. Session 1 of the review plan: E2E verification of the warm inference worker pool on CPU (happy path, concurrency, kill/timeout/shutdown semantics, cross-executor payload parity) with findings recorded in ISSUES.md, plus targeted unit tests for the uncovered parallel blocks: unmapped domain-error wrapping, dead-worker recycling and the kept-dying retry, the real worker protocol (empty and malformed lines, single-sample audio, EOF shutdown), run_inference slot semantics, JobHandle terminal-state controls, JobStore lookups, the torch-missing CUDA probe, and ServiceState failure recovery and close-with-active-lease.

## [0.91.2] - 2026-10-03

- docs: Reference documents carry Status verified stamps. Every content document in architecture/, engines/ and interface/ now names the release it was checked against (0.91.1 working tree: engines via the cross-document review, architecture and interface re-verified today); known-limitations updates its stamp after the 0.89.4-0.91.0 changes; api-and-ui.md's stale claim that only two YAML files ship now lists the four shipped profiles; the resolved issue is removed from plans/issues.md.

## [0.91.1] - 2026-10-03

- docs: Apply engine-docs review: fix aggregation/scoring-version/sidecar conflicts, fill defaults, document persona-id caveat. Fixes from the cross-document review. (1.1) The reference→speaker aggregation is quality-score-weighted in multi_reference/sub_center modes and speech-duration-weighted only in centroid mode — speaker-embeddings.md claimed equal weights and enrollment-and-persistence.md claimed duration weights; both now describe the two real levels. (1.2) The FAISS index scoring_version=3 (retrieval format) and the calibration artifact scoringVersion=2 are documented as two independently bumped counters, and the unification option is recorded in plans/issues.md. (1.3) The FAISS recovery doc and the similarity doc now name the real on-disk files: speakers.faiss, .centroids, .binary, .centroids.binary and the .json metadata sidecar. (3.1) Split-registration persona ids follow the duration ranking, so a rerun whose clustering changes can merge a different person into an existing id — the caveat is documented and the freeze/anchor options are recorded in plans/issues.md. (3.2) Missing defaults are stated: vad.threshold 0.5, enrollment.min_reference_speech_seconds 2 s, enrollment.gsm_max_correlation 0.95, search.duration_saturation_seconds 10.0, diarization.min/max_speakers 1/4, clustering_threshold 0.5, and the auto channel-merge cutoff correlation >= 0.95. (3.3) Hygiene: engines/README.md no longer claims a sa_tts document, the SQLite migration is described as additive column/table additions at open, re-enrollment reference semantics per aggregation mode are stated, candidate truncation ties break by speaker id, AudioSkippedError is explained as control flow, /v1/transcribe is documented to bypass the enrollment preprocessor, the emotion WebSocket window-edge behaviour is documented, the VAD gain ceiling's target (the decision copy) is stated, and diarization min_duration_on/off are in seconds.

## [0.91.0] - 2026-10-03

- feat: Warm inference worker pool replaces the per-request child spawn. The subprocess executor keeps one supervised child alive that loads models once and serves newline-JSON requests on stdin; it is recycled on a config change, after api.inference_worker_idle_seconds (default 900s) idle, or on death, so a model load is no longer paid per request while crash isolation stays intact.

## [0.90.0] - 2026-10-03

- feat: Watchdog frees a job slot wedged by a dead worker. JobManager releases a handle whose owning thread has died at the next begin or progress poll and reports it failed, and JobStore.fail_orphans marks still-running rows from a previous process as failed when the store opens, so a lost worker or a restart can no longer wedge every heavy operation behind JOB_BUSY.

## [0.89.7] - 2026-10-03

- maint: Replace the global simhash cache with an instance-scoped coder. SimhashCoder owns the result cache per search backend so concurrent index instances and tests can no longer observe each other's entries; simhash_codes stays as the pure uncached computation and metric_scores and score_speaker accept an optional coder.

## [0.89.6] - 2026-10-03

- maint: Deduplicate waveform slicing, segment intersection and search backend copies. sa_core.audio.slice_samples replaces the three private slicers; the emotion service reuses intersect_diarization instead of its inline copy; the NumPy and FAISS backends share add_or_update, remove and the candidate ranking tail through CandidateSearchBackend.

## [0.89.5] - 2026-10-03

- fix: Unify the JSON error shape and settle English API details. Request-validation and plain HTTP failures now answer with the same error/detail JSON shape as domain errors, with status codes mapped to machine-readable codes; the Turkish details of /v1/process/enroll became English.

## [0.89.4] - 2026-10-03

- fix: Bound rate-limiter tracking and settle its middleware ordering. The per-IP window map never evicted, so address churn grew memory without bound; the limiter now caps tracked clients (api.rate_limit_max_clients, least recently active dropped first). CORS moved outside bearer auth so preflights are answered without a token and 401/429 responses keep CORS headers.

## [0.89.3] - 2026-10-02

- docs: Simplify the interface docs: keep contracts, drop stale narrative. api-and-ui.md shrinks from 754 to 326 lines. The endpoint reference table, the job/checkpoint contract, the live-stream contract, the settings contract and the security boundary keep their content; the long per-screen debugging narratives (HTMX hx-target/innerHTML stories, duplicated subprocess and thread-budget paragraphs, and 'previously/now' changelog asides) are removed or reduced to one-line pointers to the owning section. The sidebar history entry leaves Open decisions and becomes a Decided-since note, and ui-standard.md §8 no longer restates the per-screen behaviour that api-and-ui.md owns. architecture.md drops the stale 'transitional legacy page assets' mention.

## [0.89.2] - 2026-10-02

- docs: English documentation pass: translate, deduplicate, and fill gaps. Every reference document (architecture, engines, interface, operations, artifacts) is now in English, matching docs/README.md. The SpeakerEngine package-boundary section lives once in engines/README.md instead of being copy-pasted into four engine docs; the call-center and Platt-calibration paragraphs in diarization/identification now link to their home sections; the subprocess-inference and thread-budget paragraphs in api-and-ui.md link to architecture.md. The hybrid similarity metric is explained (SimHash binary codes, hamming similarity, hybrid formula and FAISS/NumPy parity), additional search.* keys (rerank_top_m, reference_top_k, centroid_top_k, max_candidate_speakers, simhash_bits/seed, l2_transform, require_calibration) and the startup calibration artifact are documented, and known-limitations.md carries the Status verified stamp.

## [0.89.1] - 2026-10-02

- maint: Ruff format gate before commits and a formatted codebase. The agent rules (AGENTS.md verification section and the CONTRIBUTING.md pre-commit checklist) now require ruff format --check before every commit, and the four files that drifted from the format were reformatted (line wrapping and quote style only, no semantic change).

## [0.89.0] - 2026-10-02

- feat: Benchmark scores in history list and a per-run detail page. The benchmark history table now carries model, file count, Top-1 accuracy and unknown-rejection columns, and each run opens /ui/admin/benchmarks/{id}: a dedicated page with the run's scores, settings (key values plus the full configuration snapshot), data scope, per-speaker results, top confusions, failed files and the raw report. Scaling and model-comparison records list every sub-run.

## [0.88.1] - 2026-10-02

- fix: Link every catalog speaker row to its detail page. The detail page worked but the catalog's speaker table never pointed at it: the only link sat inside the inline reference card, which renders solely when the URL carries ?speaker=<id>, so a scan of the catalog offered no route to a speaker's own record and reaching it took a second click. Each row now carries the Open detail link in its actions cell, in the shared speakers partial so the live search's swapped copy offers it too.

## [0.88.0] - 2026-10-02

- feat: Select-all and deselect-all on every selectable list. A generic data-select-toggle binder (bound on load and after every HTMX swap) replaces per-list tooling: each button names its checkbox set with a selector, because the catalog's bulk boxes attach to their form via the form= attribute rather than nesting inside it. The catalog speaker table's bulk toolbar and the enroll screen's pick-from-list selector both get the Select all / Deselect all pair the duplicate report already had; the buttons act on whatever the live search or filter leaves rendered.

## [0.87.0] - 2026-10-02

- feat: Playable progress and result lists, pause/stop on every job. Every heavy job (benchmark, single and batch analysis, data-source process) now registers controllable and takes a checkpoint, so the operator always gets pause/resume/stop. The job snapshot carries currentAudioUrl when the running operation can serve the file under processing (data-source analyze and batches), and the progress card plays it. The stored enrollment result attaches each enrolled speaker's retained recordings as referenceAudio, and the outcome table renders a listen control per row; the table itself never rendered before because the template read result.items (the dict method) instead of result.get('items').

## [0.86.1] - 2026-10-02

- fix: Walk GSM phone folders recursively so a nested raw_wav_files export is found. _audio_files used iterdir, so a phone_number/raw_wav_files layout reported no audio at all and every GSM mode raised or enrolled nothing. The walk is now recursive within the phone folder, so the container is transparent and a recording still cannot cross into the neighbouring number.

## [0.86.0] - 2026-10-02

- feat: Add a per-speaker detail page with the recordings, settings and skips behind each enrollment. A reference now records the source it came from, references and profiles expose their timestamps, and enrollment runs persist their resolved settings, per-speaker outcome and skip reasons, so a speaker's provenance outlives the job. GET /ui/speakers/{id}, GET /v1/speakers/{id} and /runs answer it; the catalog, the enroll screen and a finished run link to it.

## [0.85.1] - 2026-10-02

- docs: Plan the enrolled-speaker detail page. Records what the catalog already stores per speaker and what it does not, and sequences the schema, repository, service, API and UI work needed for a per-speaker page listing the recordings used, the settings the run used and the recordings that were skipped.

## [0.85.0] - 2026-10-02

- feat: Parametric scope limit kinds and compact benchmark settings. The sample scope now supports three limit kinds instead of only per-speaker N: per_speaker (N files per speaker, the old behaviour), max_files (at most M rows in total), and max_duration_seconds (stop collecting once the selected audio reaches a total duration budget); strategy chooses the within-speaker order and file duration/size filters still run first. validate_scope rejects unknown kinds, bad strategies and non-positive limits with a 422, and POST /v1/benchmarks/run accepts limitKind/limitValue next to the existing samplesPerSpeaker for backward compatibility. On the page the metric/threshold/margin fields and the scope fields are laid out with a bench-grid (auto-fit up to three columns), so all benchmark settings fit on one screen; the limit input label sits beside the strategy select. Unit tests cover all three kinds and the round-robin behaviour for totals, and the docs describe the new limit kinds.

## [0.84.0] - 2026-10-02

- feat: Add a filter-then-sample scope to benchmark runs. The benchmark run form and POST /v1/benchmarks/run now accept a scope where mode=full keeps today's every-record behaviour and mode=sample first applies record filters (minDurationSeconds, maxDurationSeconds, minSizeBytes) and then picks up to samplesPerSpeaker per speaker via strategy (longest, median, alphabetical) — filtering always runs before sampling so the pick is made only among records that satisfy the filters. The selection logic lives in sa_app/application/benchmark_sampling.py and is shared by folder-source manifests (inventory rows), CSV datasets, and the builtin smoke run, whose 4-row manifest drops to 3 rows with per-speaker=1, so a scoped run never measures fewer rows than intended by accident. The scope panel on the benchmark page is shown only for the sample mode (:has-scoped CSS), the same idiom the analysis form uses for its operation-dependent fields, and validate_scope rejects bad modes, strategies, negative bounds and counts with a 422. Docs in benchmark-and-datasets.md describe the new options per operator.

## [0.83.26] - 2026-10-02

- docs: Retire the executed api-router-split plan. The plan file is deleted and its TODO and plans-index rows removed now that every JSON route lives in a topic router under sa_app/api/routers/ and create_app is a pure composition root. The architecture document records the new layout and the shared request lease, the known-limitations entry about the 2,373-line app.py is replaced by the current composition-root description, and ui-standard no longer lists the split as the one outstanding structural item.

## [0.83.25] - 2026-10-02

- fix: Rebuild swallowed index mismatches and keep model switches visible in fail mode. The typed search-mismatch refactor in 0.83.8 split the factory's single except branch in two and dropped the rebuild call from the typed half, so rebuildable mismatches, stale indexes over empty catalogs and on_mismatch=rebuild mode all returned a backend whose on-disk index and in-memory catalog were never refreshed. The rebuild is restored. Model, dimension, metric and index-flavor mismatches now carry a distinct MODEL_CONFIG reason that is not silently rebuildable: an operator running on_mismatch=fail is told before the on-disk index is replaced, while the configuration-apply path keeps rebuilding through its explicit rebuild_on_mismatch flag, which is the pre-0.83.8 contract the faiss parity tests encode. The real-model integration test also moves off the removed 'default' model ids onto the reviewed campplus and ecapa snapshots, which repairs the two test_real_models failures 0.83.8 left behind.

## [0.83.24] - 2026-10-02

- fix: Repair the builtin smoke benchmark and surface it with controls. Three issues on the benchmark page: (1) the builtin smoke run failed with 'No usable speech...' because the synthetic 1 s clips were rejected by the production audio floors (config/base.yaml sets min_file_duration_seconds 60), so run_builtin_smoke_benchmark now relaxes the duration/size floors for its isolated run; (2) the settings panel rendered but stayed invisible because the form reused .workflow-form .operation-field, which the scoped-field CSS hides without an operation picker — the benchmark fields now use .bench-field, which shares the grid layout but is never hidden; (3) the queued benchmark job ran without pause/stop controls, so the loop now checkpoints at every manifest row (matching execute_benchmark) and the UI job is created with controllable=True, which makes the job card offer pause, resume and stop via the existing /ui/jobs/{id}/{action} endpoints.

## [0.83.23] - 2026-10-02

- fix: Skip missing folders when listing benchmark datasets. list_benchmark_datasets called folder_inventory on every enabled folder source, so a registered source whose directory was deleted later broke the benchmark page and the /v1/benchmark-datasets endpoint with ValueError: Folder does not exist. The scan now skips sources whose folder inventory raises OSError or ValueError, so the page renders and only the usable datasets are offered; the underlying source record still surfaces its error where it is managed. A unit test pins the skip behaviour.

## [0.83.22] - 2026-10-02

- maint: Move the analysis routes into their own router and close the split. The inference endpoints (embed, verify, identify, diarize, process, emotion), folder-source processing, the three batch-analysis entry points, the six job-control routes and the live-stream websocket (17 routes) move from create_app closures into sa_app/api/routers/analysis.py, sharing the inference dispatch and playback attachment from sa_app/api/runtime.py. create_app is now a pure composition root holding ServiceState, the middlewares, the lifespan and the include_router calls. The batch-phase test slows the upload destination on the router's own reference. Paths, request models, response keys and status codes are unchanged.

## [0.83.21] - 2026-10-02

- maint: Move the enrollment routes into their own router. Single and batch uploads, recording registration, GSM analysis and enrollment, folder-source enrollment and the detected-speaker save (7 routes) move from create_app closures into sa_app/api/routers/enrollment.py together with their upload savers, checkpoint callbacks and batch helper, all parameterized by the state, job manager and data sources read from app.state. The batch-phase test patches enroll_batch on its new home. Paths, request models, response keys and status codes are unchanged.

## [0.83.20] - 2026-10-02

- maint: Move the transcription route into its own router. POST /v1/transcribe moves from a create_app closure into sa_app/api/routers/stt.py. The shared inference dispatch (execute_request, run_inference) and the playback token attachment move into sa_app/api/runtime.py so the router and the remaining app.py analysis routes share one implementation; the app.py closures now delegate to it. Paths, request models, response keys and status codes are unchanged.

## [0.83.19] - 2026-10-02

- maint: Move the data source routes into their own router. Data source listing, inventory, per-source analysis, file listing and audio streaming, registration, speaker preview, path selection and browsing, update, deletion and the retained library recording listing (12 routes) move from create_app closures into sa_app/api/routers/sources.py, reading the registry and runtime state from app.state and calling the shared path guard with explicit allowed roots. The picker test patches select_local_path on its new home. Paths, request models, response keys and status codes are unchanged.

## [0.83.18] - 2026-10-02

- maint: Move the speaker catalog routes into their own router. Speaker listing, config status, coherence, bulk actions, merge, duplicate detection with auto-merge, rename, tag, restore, reference listing and deletion, speaker deletion and the search-index rebuild (14 routes) move from create_app closures into sa_app/api/routers/speakers.py, reading the runtime through the shared request lease. Paths, request models, response keys and status codes are unchanged.

## [0.83.17] - 2026-10-02

- maint: Move the system routes into their own router. Health, version, readiness, the four configuration endpoints, embedding model listing and the six benchmark endpoints (14 routes) move from create_app closures into sa_app/api/routers/system.py. The config validators become module functions and every route reads the service state, data sources and job manager from app.state. Paths, request models, response keys and status codes are unchanged.

## [0.83.16] - 2026-10-02

- maint: Move the playback routes into their own router. POST /v1/playback/retain and GET /v1/playback/{token} move from create_app closures into sa_app/api/routers/playback.py, the first router of the api-router-split plan. Both routes read the playback store and upload limits from app.state; paths, request models, response keys and status codes are unchanged.

## [0.83.15] - 2026-10-02

- maint: Extract the request-lease runtime plumbing for the router split. The request-lease ContextVar and the lease-aware services accessor move from create_app locals into the new sa_app/api/runtime.py so the upcoming JSON routers can read the request-scoped runtime without closing over create_app state. The playback store is now exposed on app.state alongside the service state, job manager, job store and data sources. No route, request model, response key or status code changes; the api-router-split plan is marked in progress.

## [0.83.14] - 2026-10-02

- fix: Tell same-named catalog references apart by their recording. The catalog's reference table showed only the bare source file name, so references from different recordings that happen to share a name rendered as indistinguishable duplicate rows. The table now shows the recording id next to the file name whenever the reference carries one, which the payload already exposed; references without a recording id keep their plain row. The change is made in the template rather than by packing the recording id into the serialized sourceName, so the JSON reference payload keeps its clean per-field shape.

## [0.83.13] - 2026-10-02

- docs: Retire the executed audit remediation plan. All four stages of the 2026-10-02 audit plan have landed across 0.83.2 to 0.83.12, so the plan file is deleted and its index rows removed per the plans convention. The items the plan had deferred as owner decisions or larger refactors move to docs/plans/TODO.md: error-shape unification, the warm worker pool, the job-slot watchdog, cross-package deduplication, composition-root config mutation, the global simhash cache, dead-code disposal, centroid-mode re-enrollment semantics, CWD-relative defaults, the operator-UI auth model, and rate-limiter bounding. AGENTS.md's versioning section now names src/sa_app/__init__.py as the version marker and no longer describes the deleted speaker_recognition shim.

## [0.83.12] - 2026-10-02

- fix: Stop bridging silent gaps in diarization and leaking JobStore connections. SherpaOnnxDiarizer now uses the shared postprocess.resolve_overlaps instead of a private copy that lacked its contiguity check, so two same-speaker segments separated by a silent gap stay two segments instead of merging into one that claims speech through the silence; a regression test covers the gap case. JobStore._connect becomes a context manager that commits and closes, so the per-operation connections it opens no longer stay open until garbage collection claims them.

## [0.83.11] - 2026-10-02

- maint: Color whole module rows by Total coverage in the HTML report. scripts/theme_htmlcov.py now tints every data row (each file/module in index.html, class_index.html and function_index.html, plus the total row) by its Total coverage value: >=90% green, 60-90% orange, <60% red, applied to the whole row instead of only the percentage cell. The previous per-cell background injection is stripped before re-theming, so reruns regenerate clean HTML; CONTRIBUTING describes the row palette.

## [0.83.10] - 2026-10-02

- test: Gate on ruff format and cover the benchmark metric helpers. make quality ran ruff check and mypy but not ruff format --check, which the pre-push hook does, so a commit could pass the documented gate and be rejected at push; a format target is added and included in quality, and the four files the check had been rejecting are reformatted. benchmark/emotion.py and benchmark/diarization.py had no tests at all, so the sentiment mapping, the classification maths (including zero-support and never-predicted labels) and the RTTM parsing, malformed-line rejection and missing-file guard are now covered; the DER helper is exercised through a stand-in for the optional pyannote extra, which is not installed in the unit environment.

## [0.83.9] - 2026-10-02

- test: Synchronize the job checkpoint tests on events instead of blind sleeps. The pause and stop checkpoint tests now wait for an event the worker sets on arrival at the checkpoint, so the stop test needs no sleep at all and the pause test only a 50 ms grace window to observe that the call blocked; under load the tests can no longer pass vacuously before the worker thread started. The plan document records that the remaining stage-4 items are being landed by the concurrent session.

## [0.83.8] - 2026-10-02

- fix: Honour embedding.model for every provider and type the search mismatch. create_embedder forwarded embedding.model only to RedimNet2 while CAM++ and ECAPA hardcoded their snapshot, so the typed knob was silently ignored for two of three real providers; both now resolve the configured model to a snapshot folder, keep their previous model_key and snapshot as the default, accept the names earlier configurations carried, and refuse an unknown value with the valid list and the download command instead of ignoring it. The search factory decided rebuild-vs-fail by matching English wording inside exception messages; SearchIndexMismatchError now carries a reason, the factory raises and branches on it, and a corrupt index still rebuilds rather than crashing startup.

## [0.83.7] - 2026-10-02

- fix: Type the missing-source distinction instead of matching message text. SourceNotFoundError, a SourcePathError subclass, now marks the case where a retained process-save source resolved correctly but its file is gone; the API maps it to 404 while every other source-path problem stays 422, so the status no longer depends on the Turkish wording of the error message. Also reformats app.py to satisfy the pre-push ruff format check.

## [0.83.6] - 2026-10-02

- maint: Color the coverage report and its console summary. scripts/theme_htmlcov.py recolors the generated htmlcov: covered lines and cells become green, missed ones red, partial branches orange, replacing coverage.py's pastel theme; the per-file percentage cells in the index tables (index/class/function) also get the same green/orange/red background by their value. scripts/coverage_summary.py prints the per-package table with missing counts in red, 0 in green, and each percentage tinted green >=90%, orange 60-90%, red <60% (ANSI; NO_COLOR disables, colorama initializes on Windows when present). make coverage and the CI tests job both run the theme step, CI also emits --cov-report=html and uploads the themed htmlcov directory as part of the coverage artifact, and CONTRIBUTING documents the palette and NO_COLOR switch.

## [0.83.5] - 2026-10-02

- fix: Keep blocking work off the event loop and close the audit's race windows. The async inference, enrollment and batch-analysis routes now run their blocking work through run_in_threadpool instead of stalling every request, health check and SSE stream; the /v1/stream websocket takes a per-operation ServiceState lease so an admin config apply can no longer close the runtime mid-inference; batch uploads and the manifest/mapping reads are bounded to max_upload_bytes before the size check instead of reading the whole body into memory; SpeakerRepository reads take the same reentrant lock as writers so they cannot interleave with an open transaction on the shared connection; FaissSearchBackend.load swaps index state under the lock like every other mutator; IVF nprobe clamps to the effective nlist so a small catalog cannot build an index faiss rejects. The admin apply forms, duplicate merge, catalog bulk actions, enrollment inventory scan and filter preview in the UI router run their blocking work off the loop as well.

## [0.83.4] - 2026-10-02

- maint: Gate coverage and publish per-package reports. Coverage now measures branch coverage and enforces a 72% fail_under threshold via [tool.coverage] in pyproject.toml, so CI and local runs fail on regressions instead of only uploading the report. scripts/coverage_summary.py prints a per-package statements/missing/percentage table plus the branch-aware total from coverage.json; make coverage and the CI tests job both run it, and coverage.json is added to the CI artifacts. CONTRIBUTING documents the new threshold, the JSON report, the summary step, and the fixed Windows command (it previously omitted sa_tts). A new unit test pins the sa_tts TTSConfig defaults so the reserved package appears in the report instead of being an empty row.

## [0.83.3] - 2026-10-02

- docs: Fold the scratch list into the task list and fix the plans index and repository map. Audits the five items in the scratch note docs/plans/list: code-coverage HTML report already ships as make coverage and benchmark run controls landed in 0.83.0, so neither is carried over; the analyze-picker file-name/path duplication, the advanced settings form (172 fields across 14 groups with no filter) and the DeepSeek feedback review become task items, and the note is deleted. Also adds audit-remediation.md to the plans index, which was missing, and corrects the AGENTS.md repository map, which still pointed at the removed src/api/ tree and NiceGUI.

## [0.83.2] - 2026-10-02

- fix: Land the non-conflicting audit quick wins. The Docker image now starts sa_app instead of the deleted speaker_recognition package; the CLI imports serialization helpers from sa_app.api.serializers so it no longer constructs the FastAPI app, jobs.db and a temp dir on every invocation; the advanced settings form rejects a missing non-checkbox key instead of silently resetting it to empty or None, and the inert logging switches are withheld from the form; the shipped base.yaml and the configuration doc stop offering the dead logging section, which stays in the schema as a documented deprecated placeholder so saved configurations keep loading; INSTALL and the installer stop referencing a nonexistent system-requirements.txt; README states the supported Python range. The bounded-upload fix in app.py is deferred until the concurrent app.py refactor lands.

## [0.83.1] - 2026-10-02

- docs: Reduce the task list to bare items with plan links. docs/plans/TODO.md is now 23 single-line checkboxes under bare headings, with no prose, rationale or design detail. Items that already have a design link to it (Phase 5b to api-router-split.md, TTS to tts.md); the two gated items keep only their gate question. The header is a single line stating that a completed item is removed in the same commit.

## [0.83.0] - 2026-10-02

- feat: Let the benchmark page start runs and manage results. The benchmark history screen now has a run-start card with dataset, metric, similarity-threshold and margin settings; starting a run queues the existing benchmark job and streams progress in a job card under the form. Run/dataset orchestration moved to sa_app/api/benchmark_runs.py and is shared with the /v1/benchmarks/run and /v1/benchmark-datasets endpoints, so UI and API stay identical. Deleted runs are listed under a trash section with restore, alongside the existing delete/restore endpoints, and the history table links every run to its stored JSON report.

## [0.82.3] - 2026-10-02

- docs: Record the 2026-10-02 audit as a staged remediation plan. The plan covers four execution stages (quick wins, concurrency, config and error-contract integrity, test-gate quality) plus deferred items that conflict with concurrent work or need an owner decision; the duplicated short 0.80.2 changelog entry is removed so each version appears once.

## [0.82.2] - 2026-10-02

- docs: Make docs/plans/TODO.md the single task list and retire the completed provenance plan. Removes todo.list and repoints every live reference at docs/plans/TODO.md (AGENTS.md, CONTRIBUTING.md, docs/README.md, docs/operations/README.md, known-limitations.md, plans/README.md, api-router-split.md, tts.md), so there is one authoritative checklist and completed items are removed from it. Retires .opencode/plans/embedding-config-provenance.md: all seven phases shipped long ago and the file now describes current behaviour, which the plans README forbids. Records the one part that never landed, compare_configs having no application caller, as a TODO item.

## [0.82.1] - 2026-10-02

- docs: Turn the plans TODO into an itemized backlog and relocate its design content. docs/plans/TODO.md is now one checkbox per open item instead of an essay: the delivered-security history is gone, the router-split target layout and per-router rules moved to docs/plans/api-router-split.md, and the security section points at known-limitations.md and api-and-ui.md instead of restating them. Corrects the drifted app.py figures in both files (document said 2,354 lines / 69 routes, actual 2,373 / 66) and records two open items surfaced while building the duplicate-merge UI: orphaned retained-audio folders after a merge, and the store_reference_audio default.

## [0.82.0] - 2026-10-01

- feat: Show record duration in every list that lists records. Duration now appears in the analyze file picker, the enrol speaker list, the per-source inventory partial, the source-analysis subfolder list, the catalog speaker table, analysis result rows and job rows. File-level lists probe the audio header on demand through a request-scoped memo, so the source-analysis scan and its subfolder list read each header once; the catalog speaker total is a stored database aggregate because the enrolled audio is not retained. An unreadable file reads as an em dash rather than zero seconds.

## [0.81.0] - 2026-10-01

- feat: Score filter and select-all tools for the duplicate match table. The catalog duplicate report gains a minimum-similarity filter that actually removes rows rather than only unticking them, so select-all and deselect-all mean within what is currently shown. Auto is the duplicate threshold, so the default view is only the matches the detector itself would auto-merge and weaker suggestions stay one click away instead of pre-ticked into an irreversible bulk merge. The filter is a GET form outside the merge form, is clamped to 0-1, and falls back to auto on a non-numeric value.

## [0.80.2] - 2026-10-01

- fix: Keep non-dedicated stereo recordings enrollable and stop a single short call from abandoning a GSM run. Crosstalk files were being thrown away: the channel-sides mode enrolled only `VALID` recordings, so a folder whose channels are not dedicated to two speakers produced no enrollable speaker at all and raised "produced no enrollable channel speakers". Correlated channels carry one conversation, so there is no side to separate; they now enroll as `{phone}_mono` with a `None` channel index and `AudioPreprocessor.streams` merges them to mono, the same decision the preprocessor already makes for correlated channels elsewhere. The report still labels them `CROSSTALK`, so the CSV and inventory keep showing what was found. Separately, split registration turned the preprocessor's per-file duration and size floors into a fatal error: `enroll_recording` re-raises a skip as `EnrollmentValidationError`, and `register_gsm_recordings_split` let it escape, so one 16.960s call under a 111s floor killed the whole batch. A rejected or speechless recording is now logged, returned as an empty warning-only result and stepped over, so the remaining calls in the folder still register.

## [0.80.1] - 2026-10-01

- fix: Stop the filter preview from deleting the record-filter quick set. The live preview is a nested hx-post inside the quick-set form, and htmx hands a nested element its ancestor's hx-target. 0.73.0 gave the form hx-target=#enroll-filters-region so a save could swap the card back, so the preview's own innerHTML swap was applied to the region instead of its own box: about fifty milliseconds after load it replaced the region's contents, removing the card, its six inputs and the save/reset buttons and leaving only the preview table. The server response always contained the card, which is why the HTML-level test kept passing while the screen showed nothing. The preview now targets itself with hx-target=this. A browser test asserts the card, the inputs and the save button are still present after the preview has landed, and a template audit confirms no other nested hx-post inherits a form's hx-target.

## [0.80.0] - 2026-10-01

- feat: Apply the stored theme before first paint and filter the catalog as you type. The theme flash: app.js is deferred, so between parse and script <html> carried no data-theme and the dark media query decided - on an OS set to dark with a stored light choice every reload painted dark and then corrected itself. base.html now sets data-theme from an inline, deliberately non-deferred snippet reading the same localStorage key, with a test that fails if the snippet is deferred or its key drifts from THEME_KEY. Live catalog search: the toolbar stays a plain GET form for the no-JS path, and with HTMX it swaps only the speaker table, debounced at 300ms so a large catalog does not re-query per keystroke. The speakersOnly flag keeps the integrity card and the duplicate cross-check - which queries every speaker against the whole catalog, the real cost - out of the per-keystroke render; without it the route returns the whole page and the swap nests a second copy of it inside the region. The table moved into partials/catalog_speakers.html, included by catalog.html, so a search result and the page produce identical markup. The heading reports the catalog size behind a filter and a no-match search reads differently from an empty catalog.

## [0.79.0] - 2026-10-01

- feat: Close the remaining operator-flow gaps: in-place enrollment, ordered filters, confirmed catalog actions, visible picker cap. Enrollment now starts in place like analysis: the form posts into a job region and the card streams its terminal result there, with the same region partial shared by both pages and a redirect back to this page as the no-JS fallback. The record-filter quick set moves above the enrollment form, since it decides which recordings the run picks up and was rendered below the button that starts it. Every irreversible catalog action now asks first - both duplicate merges, speaker delete, reference delete and bulk delete - while restore stays one click; bulk is split into two buttons so only the destructive one confirms. source_audio_choices reports the source's total file count alongside the capped choice list and the analyze picker says when it is only partly listed, instead of a short list that looks like the whole source. The browser smoke tests were asserting a redirect to /ui/jobs that 0.76.0 had already removed.

## [0.78.0] - 2026-10-01

- feat: Offer only the analysis controls each operation actually reads. Metric is now offered to verify and process only: identify evaluates all four metrics unconditionally and emotion/transcribe never score an embedding, so the control promised an effect those runs do not have. Verification picks its reference speaker from a select over enrolled catalog speakers instead of free text, since verify loads a profile for the active model and only an enrolled id can work; a stale id from a page left open is rejected as a form error. The operation-to-field map lives in ANALYSIS_OPERATION_FIELDS, and the router drops fields the chosen operation ignores because hidden controls still submit.

## [0.77.0] - 2026-10-01

- feat: Compact duplicate-match table with checkbox merge and retained-audio playback. The catalog duplicate report is now one compact row per similarity edge with a checkbox, so several matches merge in one action; ticked matches that share a speaker are grouped and merged once, keeping the speaker with the most references. Each side of a row plays that speaker's retained enrolment audio with a recording picker, so a match can be judged by ear; when audio was not retained the row says so instead of offering a dead control.

## [0.76.0] - 2026-10-01

- feat: Keep the operator on the analyze page when a process run starts. Starting an analysis operation no longer navigates to /ui/jobs. Over HTMX the form posts into a new #analysis-job-region on the same page and the job card swaps in there, streaming itself to a terminal result, so the chosen file, operation, metric and speaker ID survive the run and the next one starts without re-selecting them. A rejected submission swaps the same region at its 422/409 status so the error is read next to the form that caused it. Without JavaScript the classic PRG still applies, redirecting back to /ui/analyze with ?job= so the card renders there too.

## [0.75.0] - 2026-10-01

- feat: Catalog duplicate cross-check and merge actions in the operator UI. The duplicate-speaker detection that already existed behind /v1/speakers/duplicates is now reachable from the catalog page: an on-demand cross-check lists auto-merge clusters with per-pair similarities and advisory signature pairs, and per-cluster, per-pair and merge-all actions absorb speakers, drop identical audio and re-select active references. Adds a Benchmark entry to the left panel.

## [0.74.0] - 2026-10-01

- feat: Show a process-result summary under the job progress bar. Terminal job cards now render outcome counters between the progress bar and the detail: enrollment runs report processed candidate audio files, new speakers, speakers added to the existing catalog and skipped speakers, while single-file process/identify runs report detected speakers split into matched and unknown. New-vs-existing comes from EnrollmentService.has_profile(), asked before each enroll because a successful enroll always leaves a profile behind, and the run aggregates total_files/new_count/existing_count on BatchEnrollmentResult.

## [0.73.0] - 2026-10-01

- feat: No-reload saves for enroll record filters, admin settings and source-analysis drill-down. The three screens that reloaded the whole page on every save or navigation now swap only their region with HTMX, while the no-JavaScript PRG/redirect fallbacks stay unchanged. The enroll record-filter quick set, both admin settings screens (runtime and whole-schema advanced, the latter carrying the paths summary card with it since the schema can change those paths), and the source-analysis subfolder, breadcrumb and pagination drill-down all re-render in place. A rejected submission echoes the typed values back instead of silently reverting, and a successful one reflects the persisted state, re-read from the registry or the service tree.

## [0.72.0] - 2026-10-01

- feat: Per-source record-filter quick set with live preview on the enroll screen. Each managed folder source can save a quick set of record-filter knobs (minimum duration, head/tail crop window, maximum duration, minimum file size and the over-duration policy) that replaces the base audio configuration for enrollment runs of that source; blank fields keep following the global audio configuration and the standard effective_audio_config folds still apply on top. The set persists on the data-source registry record (recordFilters column, idempotent migration) and is honored by both the UI and the JSON enroll endpoint through a run-scoped EnrollmentService.with_audio_config clone that shares the live service graph. The enroll screen pre-fills the form, saves or clears it via POST /ui/enroll/filters (PRG) and shows the predicted per-cut-off effect while editing via the POST /ui/partials/enroll/filter-preview HTMX partial.

## [0.71.0] - 2026-10-01

- feat: Compact paginated subfolder list with stats above the browser. Move the recording length/size distribution card above the subfolder browser, and render the subfolder list as a compact multi-column grid with server-side pagination (36 per page, source/path-preserving pager, clamped pages).

## [0.70.0] - 2026-10-01

- feat: Merge source-analysis histograms with subfolder drill-down. Show record length and file size in a single histogram: the duration and size distributions now share one chart box and a Duration/Size toggle, with both data series baked server-side so each keeps its own units and table fallback. Add folder drill-down: collect_recording_measures/list_subfolders accept a root-relative subpath, the page rescans only the clicked subtree (path traversal rejected), and a breadcrumb trail plus clickable subfolder list with file counts lets an operator walk the corpus folder by folder.

## [0.69.5] - 2026-10-01

- fix: Close the in-page option list when its select is swapped out. On an HTMX swap the open .select-listbox overlay outlived its <select> and lingered until an unrelated outside click; htmx:beforeCleanupElement now drops it alongside the media streams. Options carry ids and the focused select tracks aria-activedescendant so keyboard navigation is announced like the native control. Verified by a runtime loop audit over every /ui page: one interval that never stacks across repeated afterSwap re-inits, zero idle requestAnimationFrame frames and long tasks, flat DOM and heap.

## [0.69.4] - 2026-09-30

- fix: Stop native select popups from hanging the X11 compositor. Opening a native <select> popup makes Chromium spawn a separate X11 override-redirect window to draw the option list. On some driver/compositor combinations that window latches in a repaint loop that pins the Xorg server at 100% CPU until the popup closes - and because the loop lives in the browser process, not the page, restarting the app server does not clear it. We cannot fix Chromium's popup, but the app can stop opening it: on pointer devices (hover:hover and pointer:fine) bindCustomSelects renders the option list in-page so no OS popup window is ever created; touch devices keep the native control. The native <select> stays in the DOM holding the value, label association and firing the same input/change events, so form submission, HTMX triggers and data-audio-picker are unchanged.

## [0.69.3] - 2026-09-30

- fix: Sync the waveform cursor with absolute playback time. The job-result waveform wired the audio element's timeupdate to wavesurfer's seekTo(), which takes a 0-1 progress fraction, so elapsed seconds were fed as a ratio: on a 15 s clip at 4.8 s the playhead drew progress width and clip-path at 476% and the waveform's played portion was clipped out of view. Feed the absolute-time setter setTime() instead (verified mid-playback: 28.9% at 4.76 s). Record the seekTo/setTime unit contract and the Xorg CPU investigation in lessons-learned.

## [0.69.2] - 2026-09-30

- fix: stop make run from discarding the saved GUI configuration. The run target unconditionally set SPEAKER_CONFIG=config/base.yaml, which made the loader ignore .gui-local.json - the file the admin screen's Save and apply writes - so every make-run launch silently reverted allowed_data_roots and hid registered sources. SPEAKER_CONFIG is now set only when CONFIG is passed explicitly on the command line; a plain make run prefers the saved GUI state like a direct uvicorn launch does.

## [0.69.1] - 2026-09-30

- fix: Move the job status strip into the left panel. The panel-only-chrome change left the live job/readiness bar in the content column, so the panel was not the only chrome after all. Render the strip under the brand inside the sidebar and restyle it as a compact wrapped tile that adapts to the light and dark palettes; the JavaScript updater still targets #job-strip, so live updates are unchanged. On narrow screens the status takes its own full-width row between the brand/controls row and the horizontally scrollable destinations. Update the shell test and the UI docs.

## [0.69.0] - 2026-09-30

- feat: Make the left panel the shell's only chrome. Remove the top header and fold its brand, language switch and theme toggle into the left navigation panel, so the panel is the shell's single piece of chrome and the content column gets the full width. The shell grid now spans 'side' across every row and the panel is sticky and full height; below 900px it lies flat above the page, with the brand and the controls sharing the first row and the destinations becoming a horizontally scrollable strip. Update the shell unit test and the UI docs, and drop the now-unused dark-header token.

## [0.68.5] - 2026-09-30

- fix: stack the data-source and source-analysis sections full width. Rename the two-column split-layout to a single-column stack-layout so the add-source form stacks above the inventory table and the duration histogram stacks above the size histogram, giving each full content width.

## [0.68.4] - 2026-09-29

- fix: render verification decisions in the job result card. The verify operation returns a flat {speakerId, decision, similarity, threshold} envelope that the speaker_results filter did not recognize, so the identity gauge and match table were skipped and the ACCEPT/REJECT decision was only visible inside the collapsed raw JSON. The filter now folds that envelope into a single row, mirroring identify, process and bare-candidate results, with a regression test covering all four shapes.

## [0.68.3] - 2026-09-29

- fix: keep the language switch return address intact. The header language links spliced the current page's raw path and query into their next parameter, so everything after the first ampersand was parsed as a sibling of the switch's own query and silently dropped on the redirect: switching language on a filtered page (a catalog search, or an analysis operation plus source) came back with the operator's state truncated. A page without a query also redirected to a dangling '?'. The return URL is now built without a dangling separator and percent-encoded where it is embedded, and a regression test follows the literal rendered link instead of building the request programmatically, which is how the old cookie tests missed this.

## [0.68.2] - 2026-09-29

- fix: left-align every entry in the navigation panel. Pico's generic nav ul/li rules centred the panel rows and hung each link outside the list with negative margins, so every icon landed at a different x. Reset those defaults inside .side-nav and add a Playwright regression test that pins all row, icon and label edges to one column.

## [0.68.1] - 2026-09-28

- fix: report source-analysis cut-offs exactly as enrolment applies them. The 0.68.0 evaluator compared each registration cut-off against the corpus in isolation, but AudioPreprocessor gives an active head/tail crop window precedence over the max-duration policy, so the page claimed files would be rejected for exceeding max_duration_seconds while enrolment actually cropped them to the window; overMaxDuration is now null while a window is active and the cut-off card shows an explicit not-applied note. A zero-second analysis window (allowed by AudioConfig) was also treated as an active crop even though the preprocessor ignores non-positive windows, and the collect_recording_measures docstring claimed unreadable files were recorded with their size although registration rejects them at load time before any cut-off; both now match the pipeline.

## [0.68.0] - 2026-09-28

- feat: add data-source analysis page with duration and size histograms. New /ui/source-analysis screen and GET /v1/data-sources/{id}/analysis endpoint measure a folder source's recording duration and size distributions (header probe per file, speaker-pattern aware) and compare them against the effective registration cut-offs, reporting how many files enrolment would skip, reject or crop, with warnings when a threshold or crop window misses most of the corpus.

## [0.67.0] - 2026-09-27

- feat: Add source-browser navigation and registered-source editing. The source browser lists every entry inside the allowed roots - dotfiles, symlinks and all file extensions, directories first - and gains up/roots navigation arrows plus an editable path field whose Go button reloads any location, with failures rendered inside the partial. Registered sources get a Duzenle disclosure form (name, path, type, folder layout, speaker pattern) and a Yenile action backed by DataSourceRegistry.update; a name-only edit skips the re-scan. The /v1/data-sources/browse response keeps directories/files and now fills files for folder sources too.

## [0.66.1] - 2026-09-27

- maint: Satisfy the pre-push format gate with a repo-wide ruff format run. The pre-push hook runs ruff format --check, and eight files were unformatted: comment alignment in the Python code blocks of five engine documents plus two blank-line and one line-wrap difference in source and test files. This is a formatting-only change with no behavioural effect, kept in its own commit so the engine-split and UI-refresh commits stay surgical.

## [0.66.0] - 2026-09-27

- feat: Drop the fake-state checklist from the workspace. The workspace's 'first check' card rendered a static check mark for sources and arrows for enrolment and analysis regardless of the real state, duplicating the workflow steps with marks that never changed. The card is removed together with its orphaned i18n keys and CSS; the live readiness figures in the hero and the workflow steps carry the setup state, and the configuration warning the card happened to contain is now a page-level notice under the workflow. With this the three-step UI refresh is complete (0.64.0-0.66.0), so the ui-refresh plan is retired per the plans-folder convention and its delivered behaviour is recorded in docs/interface/api-and-ui.md; the plans index notes the retirement.

## [0.65.0] - 2026-09-27

- feat: Turn the analysis operation picker into described radio cards. The operation select on the analysis form becomes a native radio group presented as cards, each carrying the operation name and a one-line description of what it produces, so the most-used control on the screen is self-explanatory without JavaScript. The radio input stays in the accessibility tree (opacity-hidden, group semantics and focus preserved) and the checked card is highlighted with sibling selectors, with dark-theme variants in both dark trigger blocks. _ANALYSIS_OPERATIONS grows a help key per operation so the i18n completeness test covers keys a literal template scan cannot see. The submitted form field is unchanged, so the POST contract, the ?operation= deep links and the source picker's hidden carry-through field behave exactly as before.

## [0.64.0] - 2026-09-27

- feat: Align the analysis timelines and split the result into two columns. The sentiment strip moves out of the emotion section into the media block, directly under the speaker timeline, so both time-aligned strips share the audio's time scale and one glance shows who spoke when and how they felt; the timestamped window list stays in the emotion section as the accessible fallback. The result blocks reorganise into a two-column grid on wide screens - outcome (gauge, chart, match table, emotion) beside a height-bounded transcript column - collapsing automatically to one column when either side is missing or the viewport is narrow, so a transcript-only result keeps full width. DOM order is outcome-then-transcript so keyboard focus and reading order match the visual order. No payload, route or partial contract changes; the raw JSON details and CSV link stay full-width below.

## [0.63.8] - 2026-09-27

- docs: Retire the delivered UI plans and record the UI refresh plan. ui-adoption.md (delivered through Phase C) and the rejected revizeUI.md pitch are deleted; the delivered features are recorded in ui-standard.md section 8 and the rejected stack in its section 4, the decision-gated call-queue and file-comparison ideas move to plans/TODO.md, and the stale known-limitation bullets that described the pre-0.51 result dump and the unused SSE client are corrected. The new plans/ui-refresh.md scopes the next presentation work: aligned timelines and a two-column analysis result, an operation picker with descriptions, and removal of the fake-state workspace checklist, all layout and copy only on the existing stack.

## [0.63.7] - 2026-09-27

- docs: Retire the engine-split plan and clean the stale plan documents. engine-split.md is removed now that the split has landed; the one item it left behind, splitting api/app.py into routers, moves to todo.list and keeps its design notes in plans/TODO.md. The remaining plans are re-pointed at the post-split package layout: ui-adoption.md's snapshot section is marked as taken at 0.50.2 instead of claiming to describe the current tree, tts.md's module paths and version instruction are corrected, and revizeUI.md gains the disposition header that ui-adoption.md task 0.1 asked for. Live links to the deleted plan and the stale code paths in docs/README.md and the architecture and UI-standard documents are fixed.

## [0.63.6] - 2026-09-27

- maint: Reserve the sa_tts engine slot and delete the speaker_recognition compatibility package (engine-split phases 6 and 7). `sa_tts` exists as an engine package holding only the typed `TTSConfig` section and the package contract from `docs/plans/tts.md`, so the boundary and import-isolation tests already cover speech synthesis before any runtime lands; an empty `tts` extra reserves the install slot. With the last consumer re-pointed, the import-only shim that carried the pre-split paths is removed and `src/` now holds nothing but the six `sa_*` packages. The distribution version marker moves to `sa_app/__init__.py`, the console entry point and the CI coverage target name the new packages, and the boundary test now fails if the shim reappears or an undeclared top-level package is added.

## [0.63.5] - 2026-09-27

- maint: Move the host layer into the sa_app package. The FastAPI app, web UI assets, CLI, benchmarks, the application helpers and the data-source catalog now live in sa_app, together with the wheel-shipped logo. Configuration is assembled in sa_app.config.assembly from the section each engine owns, and the composition root moved to sa_app.orchestration.services. Launch commands (Makefile, README, INSTALL, docs) now name sa_app, since a python -m entry point cannot run through a re-export shim.

## [0.63.4] - 2026-09-27

- maint: Move the speaker engine into the sa_speaker package. Embeddings, vector search, matching, calibration, identification, enrollment, the SQLite catalog, the result types and the speaker configuration sections now live in sa_speaker, which imports only sa_core. The end-to-end processing moved into a new SpeakerEngine facade with its own composition root, so the engine is usable headless; the host create_services only adds emotion and speech-to-text on top of it. The legacy speaker_recognition modules are import-only shims.

## [0.63.3] - 2026-09-27

- maint: Move speech-emotion recognition into the sa_emotion engine package. The emotion analyzer, the window-based service, the result types and the emotion configuration section now live in sa_emotion, which builds only on sa_core. VAD and diarization became optional injected collaborators typed against the sa_core interfaces, so create_emotion_service and analyze_audio moved to sa_app.orchestration where concrete backends are chosen. The legacy speaker_recognition.emotion package is an import-only shim.

## [0.63.2] - 2026-09-27

- maint: Move speech-to-text into the sa_stt engine package. The transcription engine, its provider adapters, the artifact-writing service and the stt configuration section now live in sa_stt, which builds only on sa_core and imports no other engine. The legacy speaker_recognition.stt package is an import-only shim and the tests point at the new home.

## [0.63.1] - 2026-09-27

- maint: Move the shared primitives into the sa_core package. Audio, VAD, diarization, utilities, exceptions, the shared dataclasses and the shared configuration sections now live in sa_core; the telephony stream handler moved to the new sa_app host layer because it drives both the speaker pipeline and the emotion service. The speaker_recognition package stays as an import-only compatibility shim, and tests/unit/test_architecture_boundaries.py plus test_engine_import_isolation.py now machine-check the package boundaries.

## [0.63.0] - 2026-09-26

- feat: Replace the header navigation with a left panel and add STT and Emotion deep links. The primary navigation moves from the header into a fixed-width left panel, and the header keeps only the brand, the language switch and the theme toggle so no destination is duplicated. Nine entries: the seven screens plus Speech to text and Emotion. Those two are not screens, they are operations of the analysis form, so they deep-link into it with ?operation= preselected; the router validates the value against _ANALYSIS_OPERATIONS, ignores an unknown one rather than erroring, and the source picker carries the operation through a hidden field so changing the source does not drop the deep link. Each entry pairs an inline SVG icon with a visible label, so nothing depends on recognising the picture, and the active entry is marked with aria-current; the two operation entries mark themselves rather than marking Analysis, because the operator asked for a function and not for the screen that hosts it. The inventory lives in _NAV_ITEMS in api/routers/ui.py rather than in the template, so an entry pointing at a route that no longer exists fails a test instead of 404-ing an operator, and the panel label keys are checked by test_ui_i18n because its literal scan cannot see a key the router supplies. The shell is a two-column CSS grid that collapses to a horizontally scrollable strip below 900px, keeping the one-column rule at narrow widths; the panel is sticky under the header and its rows are 44px tall. Fixing the panel surfaced a pre-existing bug: _render derived the page key by splitting the template name on a slash, which left sources.html as the key, so no navigation ever marked the sources screen as current. It now takes the template stem. There is deliberately no Record entry: /v1/stream is hard-wired to 8 kHz two-channel PCM16LE with split_channels diarization, a browser microphone is mono, and ui-standard section 5 already forbids a browser live-STT screen. TTS remains unimplemented and is not in the panel.

## [0.62.1] - 2026-09-26

- fix: Stop offering app.mode on the advanced settings page. The advanced form rendered app.mode as a dropdown, but no code path reads the key: the workspace, sources, enrolment, analysis, jobs and catalog screens are all served at once, so the control offered a switch that changed nothing. The key now goes through a NOT_EDITABLE set in ui/advanced_settings.py that is filtered during the schema walk, and the page shows app.device alone. The key itself stays in AppConfig because config/base.yaml, config/demo.yaml and every saved .gui-local.json set it, and StrictModel forbids unknown keys, so removing it from the schema would stop those files loading rather than silence a dead option; a save writes the active value back unchanged, and a test posts app.mode=benchmark directly to prove the merge ignores a key the page never renders. The drift guard subtracts the withheld set, and a second test fails if an entry is added there without a recorded reason, so the exception list cannot grow silently. UI standard rule 11 and the API/UI reference record the rule.

## [0.62.0] - 2026-09-26

- feat: Add an advanced settings sub-tab that edits the whole configuration schema from the GUI. Settings gains a second sub-tab at /ui/admin/settings/advanced, next to the nine keys the service screen already edits. Its fields are derived by walking ApplicationConfig (ui/advanced_settings.py) rather than listed by hand: a key becomes editable the moment it is declared, a new annotation the walker cannot map raises TypeError so it fails a test instead of producing an unreachable field, and a unit test compares the rendered paths against an independent schema walk so drift is caught. Labels are the dotted configuration keys, which keeps the machine-facing surface English while section titles, buttons and notices are localised; sections are native details disclosures so the screen works without JavaScript. Three buttons map to the existing JSON endpoint semantics - validate only, apply at runtime, and save - and a rejected submission is re-rendered with the typed values and an error that names the offending key. The atomic .gui-local.json write moved out of the /v1/config/save handler into config.loader.save_local_config so the endpoint and the screen cannot drift apart; applying now happens before the write, which keeps the same guarantee that a failed apply leaves the file untouched and the same transaction reporting when the write itself fails.

## [0.61.0] - 2026-09-26

- feat: Show every nav destination and densify the operator shell. Pin Pico's viewport-scaled root font to 100% so the web-first layout fits a normal screen, list all seven destinations in the header instead of a 'Daha fazla' menu, define the missing sr-only rule that leaked captions and column headers, and make the Jobs view action an explicit bordered control that scrolls to the selected job via #job-panel.

## [0.60.0] - 2026-09-26

- feat: Add a resume summary and readiness figures to the operator workspace. The workspace hero now reports source readiness and catalog coverage beside the primary action, and a new grid card links to the newest completed durable job that carries a result, so an operator can resume without opening Jobs. Coverage is read inside the runtime lease and degrades to a readable unavailable label instead of failing the page; the summary reads JobStore rather than the live manager and therefore survives a restart. Copy is added to both locale catalogues and covered by two deterministic unit tests, with the UI standard, API/UI reference and UI adoption plan updated to record the delivered C2/C3 observations.

## [0.59.2] - 2026-09-26

- fix: Localise the duration units and stop rendering an empty score chart. The duration filter read Turkish units whatever the locale, so English pages showed sn/dk/sa; it now reads the page translator through the catalogue, and the app.js chart label and timeline tooltip come from the same catalogue. The score chart is revealed only after Chart.js paints a canvas, so a result with no candidate scores or a blocked CDN falls back to the match table instead of a blank bordered box.

## [0.59.1] - 2026-09-26

- fix: repair the dark-theme secondary buttons and cover the unusable-source notice. Secondary anchor buttons kept the light palette's dark-navy text, which was unreadable on the dark surface, so both dark trigger blocks now apply the tile/foreground pairing used by the dark nav. The enrolment scope fields also become a grid at rest so their label and input keep their spacing where :has() is unsupported, and a deterministic test now exercises the unusable-source notice on the enroll and analyze pages for a usable, disabled, removed and English-localised source.

## [0.59.0] - 2026-09-26

- feat: Fix the operator UI layout, theme and source selection and repair the demo run. Repair the muted surfaces that painted dark, restore the header controls and anchor-button boxes, give the sources table the wide column, explain unusable sources on the enroll/analyze pages, progressively disclose the scope fields, and make config/demo.yaml a complete weight-free profile so make run-demo needs no extra flags. The .inventory block in partials/source_row.html remains pre-existing dead code (its grid-column is unused) and is left untouched; README still says three YAML files ship while the config table lists four rows, a pre-existing mismatch left as-is.

## [0.58.0] - 2026-09-26

- feat: Localise the operator UI in Turkish and English with a no-JavaScript header switch. Every template, the HTMX-swapped job partial and the strings app.js writes are now served from a 328-key catalogue in ui/i18n.py, with Turkish as the source language and the lookup fallback so a missing entry degrades to readable Turkish instead of a raw key. Translation happens on the server rather than as a client-side swap: the standard makes server HTML the single source of truth, a browser swap would leave the page half-translated without JavaScript, and it would need the shared client store the no-framework rule forbids. The header switch is two plain links to GET /ui/lang/{locale}?next=..., which sets the sesatlas-lang cookie and 303-redirects back, so it works with JavaScript disabled and survives a reload; next is validated as a same-origin path. Only presentation is translated - API paths, payload fields, configuration keys and their values, job kind/state, speaker types and CSV headers stay English because scripts, logs and API clients read them, and operator-entered data is never translated. Fixes a bug the change surfaced: five HTMX partial render paths bypassed the page context and would have raised 't is undefined'; they now share one partial helper. Covered by a unit test that walks the templates and app.js for missing catalogue keys, untranslated entries, Turkish characters left in English text and off-site redirects, plus a Playwright test that switches language, checks the shell and a second page, and confirms the choice persists.

## [0.57.3] - 2026-09-26

- docs: fold the standalone UI status document into the UI standard and remove it. `interface/ui-scope.md` recorded the delivered operator surface, but its route inventory duplicates the per-screen description in `interface/api-and-ui.md` and its stack summary duplicates the standard's own §1, so it was a third place to update for every UI change. Its unique content is now §8 of `interface/ui-standard.md`: the shared contract with the API, the compatibility and retirement record, the verification baseline, and the explicit non-goals. The standard is the single place a UI reader has to check, and the plans that referenced the old file are repointed.

## [0.57.2] - 2026-09-26

- docs: reorganise `docs/` into five clusters and rebuild the index. The folder mixed current-state reference, binding standards and unimplemented plans in one flat list, so it was impossible to tell from a filename whether a document described the running system or a proposal. Documents now live in `architecture/` (layers, pipeline, configuration profiles), `engines/` (one document per engine, named to match the planned `sa_*` packages so the engine split becomes a re-path rather than a rewrite), `interface/` (REST API, web screens, the binding UI standard, delivered scope), `operations/` (benchmarks, artifact inventory, known limitations, engineering lessons) and `plans/` (designed but not implemented). Each cluster gains a README stating what belongs there and where new findings should be recorded.
- docs: rewrite `docs/README.md` as a real index: a "read this before changing X" table, a cluster table, the current-implementation map with relevant code, and a conventions section covering the English documentation language, one-fact-one-home, status stamps and the rule that plans are never current state. `CONTRIBUTING.md` now records the cluster layout and states that the documentation folder does keep subdirectories, which the previous wording denied.
- docs: every internal link, backtick path reference and external reference is repointed, including the three in-code and test references to the UI standard. Verified by resolving every `docs/*.md` path in the repository.

## [0.57.1] - 2026-09-26

- fix: correct the UI standard's claim that container deployment does not exist. The repository ships a `Dockerfile` and `config/application-docker.yaml`, so the previous statement that Docker is "not part of this project's scope" was wrong: a container image is supported and documented, and only Kubernetes/managed deployment is out of scope. The file also described storage as single-VM without mentioning the image. This correction was introduced by the 0.50.2 rewrite and is fixed here before the documentation is reorganised.
- docs: delete `docs/ui-ux-review.md`. Its critical-issues section reviews the retired five-destination workspace, and it claimed a persisted TR/EN language switch that has never existed in the packaged UI (templates and static assets contain no i18n code; the document is fixed at `lang="tr"`). The one still-current item, its "Recommended next iteration" list, is now carried as deferred UX observations in the UI adoption plan.

## [0.57.0] - 2026-09-26

- feat: Add a dark-mode toggle that persists and follows the OS preference by default. The header gains a 44px theme toggle that publishes aria-pressed for the dark state and an aria-label naming the action it will perform next. The choice is stored in localStorage (sesatlas-theme) and applied as data-theme on the html element. With nothing stored the page follows prefers-color-scheme live; once a choice is made it is never overridden by a later OS change. The OS path still works with JavaScript disabled, because the dark palette remains a CSS media query: its colours were lifted into --dark-* custom properties so the media query and the explicit data-theme=dark rules resolve one shared palette, and an explicit light choice always wins. Two Playwright tests cover persistence across reload, an explicit choice surviving an OS change, and the OS driving the theme when nothing is stored; the dark header was also checked visually.

## [0.56.0] - 2026-09-26

- feat: Make the single job slot legible: Turkish busy message naming the holder. A second heavy job is still refused rather than queued, per obey_UI section 5, but the refusal is now operator copy instead of the raw English JobBusyError string. A new _busy_message helper reports that the single heavy job slot is occupied, names the running kind and the file it is on, and points at the Jobs page; UI copy is Turkish while the machine-facing error text stays English per rule 10. The job strip gains a 'tek slot' note explaining why a new job cannot start, in both the server-rendered partial and the JS renderer. No queueing, waiting room or queue position was added. Fixes a pre-existing bug: the strip and the busy message read active_job 'current', but the job snapshot names the file 'currentFile', so the current file had never actually been displayed. Covered by a unit test on the message and a Playwright test that occupies the slot and asserts the second request is a 409 carrying the Turkish explanation and the strip note.

## [0.55.0] - 2026-09-26

- feat: Drive job progress over SSE with a polling fallback. The running job card no longer self-polls every second. It is wired to data-job-stream and the enhancement opens EventSource on /ui/jobs/{id}/events, which already existed and emitted change-detected full job snapshots. The stream is used only as a notification channel: when a job reports a terminal state the stream closes and the card is re-rendered by the server through the same HTMX partial endpoint, so the partial is never re-implemented in JavaScript and server-rendered HTML stays the single source of truth. If the stream cannot be opened or drops mid-run the previous 1s HTMX poll is restored, so a missing push channel degrades to the old behaviour rather than freezing the card. Streams are closed on htmx:beforeCleanupElement and pagehide to avoid leaking connections. A Durumu yenile link gives a no-JavaScript path. Verified by two Playwright tests: one asserts a real request to /events, that the card carries no poll attribute and that the terminal card is server-rendered with its result table; the other blocks /events entirely and asserts the card still reaches completed.

## [0.54.0] - 2026-09-26

- feat: Add a server-rendered identity gauge and fix identify results rendering nothing. The result card now leads with an identity gauge: top-1 identity, raw similarity, metric and MATCH/UNKNOWN decision. It is drawn entirely on the server as a conic-gradient arc scaled by a new similarity_pct filter that clamps the -1..1 similarity range into a 0-100 sweep; the arc is aria-hidden and the numbers are real text, so the headline needs no chart library and no JavaScript, and a Playwright test asserts it with java_script_enabled off. Fixes a pre-existing gap: the card only read speakers/candidates, but the identify operation returns results[], so an identify job rendered nothing but raw JSON. A new speaker_results filter normalises the identify/process/bare-candidate envelopes, and the gauge, match table, score chart and speaker timeline now all work for identify as well; the table gained a Metrik column, which matters for the multi-metric identify result. The speaker timeline de-duplicates identical time ranges because identify repeats the same segment once per metric. Covered by unit tests for the filters and a browser test that runs with JavaScript disabled.

## [0.53.0] - 2026-09-26

- feat: Show emotion and sentiment over time on the analysis result card. An emotion result now renders a Duygu analizi block: dominant emotion and sentiment chips in the heading, a strip aligned to the recording duration coloured per sentiment window (positive green, negative red, neutral grey) with an emotion/score tooltip, and a timestamped window list. The list is server-rendered through new emotion_windows and emotion_overall Jinja filters and is the accessible no-JS fallback; the strip depends only on the payload and the native audio duration, so no optional library is required. Windows without a summary carry no sentiment and are omitted. Both payload shapes are accepted: the standalone emotion operation returns tracks at the top level while process nests the same object under an emotion key. Two latent defects fixed on the way: the duration helper now retries on loadedmetadata because an element can report readyState 1 with a still-NaN duration (the same latent bug affected the speaker timeline), and the sentiment enhancement no longer shares the enhanced flag that initWaveform already sets, which had made it a silent no-op. Covered by unit tests for both payload shapes and defensive inputs, and a Playwright test against the fake emotion provider.

## [0.52.0] - 2026-09-26

- feat: Show a clickable transcript on the analysis result card. A transcribe result now renders a Konuşma metni block instead of only raw JSON: transcript.segments[] is grouped into readable utterances on a 0.6s silence gap by a new Jinja filter (utterances) and each line is a real button carrying data-seek, so it is keyboard reachable. Clicking a line seeks the shared native audio element, clamped to the track, and the optional waveform follows through the existing timeupdate bridge. A timestamp filter renders mm:ss jump targets and tooltips. The original step asked for a two-column caller/agent chat; TranscriptSegment carries only start, end, text and confidence with no channel or speaker field, so that layout is not derivable from the payload and is recorded as a data gap rather than faked. Covered by unit tests for the grouping and timestamp rules and a Playwright test using a stub STT engine that asserts two grouped utterances and a seek to the second utterance's start.

## [0.51.0] - 2026-09-26

- feat: Draw a speaker timeline on the analysis result card. The job result card now renders a speaker timeline from the payload the server already embeds: speakers[].segments[] (or the diarize operation's segments[]) are laid out as percentage-positioned strips over the audio duration, coloured per speaker label, each carrying a readable text label (identity, else 'Konuşmacı N' instead of the internal SPEAKER_00 handle) and its time range in the tooltip. The waveform, the score chart and the result tables all read one embedded payload. The timeline deliberately depends on nothing but that payload and the native audio element's duration, so it still renders when the optional wavesurfer or Chart.js bundles cannot load; the native audio and tables remain the fallbacks per obey_UI rule 3. wavesurfer's regions plugin was evaluated and rejected: it attaches as WaveSurfer.Regions rather than its own global, the core bundle overwrites window.WaveSurfer so load order matters, it requires an explicit registerPlugin call, and in 7.8.6 its region elements have empty class names and cannot be styled or asserted. Covered by two Playwright tests: segment count, labels and geometry against the payload, and a run with the optional libraries blocked.

## [0.50.2] - 2026-09-26

- docs: rewrite `docs/obey_UI.md` as an as-built UI standard and move the engine-separation and UI-adoption plans into `docs/`.
  - The old `obey_UI.md` was a pre-implementation recommendation that asserted session-cookie auth, a Redis/Celery path, Docker Compose and ECharts as the finalized stack. None of those exist; Redis/Celery and Docker are explicit non-goals. It now records the implemented stack, ten hard UI rules, the engine/app layering boundaries, and the real capability limits (mono browser input vs the 2-channel `/v1/stream`, no word timestamps, single job slot, SSE without a client).
  - `sesatlas-engine-split.md` and `revize-ui-adoption.md` moved from the plan workspace into `docs/`, with cross-references updated and all prescriptive version numbers removed (version is decided at commit time).
  - `docs/README.md` now indexes the governing standard and the plan documents.

## [0.50.1] - 2026-09-25

- docs: condense the completed operator UI migration plan into a current delivery and compatibility status record.

## [0.50.0] - 2026-09-25

- feat: retire the legacy Python-generated UI stack. Remove old inline HTML/CSS/JavaScript modules, redirect legacy pages and asset URLs to the packaged operator UI, replace old string-level tests with route and asset retirement coverage, and update operator documentation.

## [0.49.1] - 2026-09-25

- fix: render HTMX validation failures in place. Swap HTML error partials into the source list without a full-page reload while preserving the native form fallback, with Playwright coverage.

## [0.49.0] - 2026-09-25

- feat: add SQLite source browsing to the operator UI. Expose folder and database browser modes, automatically select the matching source type when a path is chosen, retain direct path entry without JavaScript, and add route and Playwright coverage.

## [0.48.0] - 2026-09-25

- feat: improve allowed-root source browsing. Add accessible path-selection controls that populate the source form with JavaScript, preserve direct path entry without JavaScript, fix query-string links in the browser partial, and add unit and Playwright coverage.

## [0.47.1] - 2026-09-25

- fix: harden durable UI job controls and result serialization. Convert filesystem `Path` values before JSON snapshots, reject pause/resume/stop requests for non-controllable jobs, and document the control contract.

## [0.47.0] - 2026-09-25

- feat: replace the legacy GUI with a responsive operator UI. Add packaged Jinja pages and static assets for the source, registration, analysis, catalog, job, and admin workflows; share source enrollment and analysis services with the existing API; persist UI job results; preserve legacy deep links; and add browser, unit, packaging, and responsive-layout coverage.

## [0.46.0] - 2026-09-25

- feat: add reserved robot IVR profiles. Persist a protected ROBOT catalog identity with ROBOT tagging, expose speaker tag updates through the API, and document robot/IVR enrollment.

## [0.45.0] - 2026-09-25

- feat: add quality-aware reference weighting and metric calibration. Persist SNR metadata, include VAD activity and SNR in reference reranking, and support per-metric sigmoid calibration profiles with fingerprinting and regression tests.

## [0.44.1] - 2026-09-25

- test: add responsive keyboard regression coverage. Exercise workspace tab keyboard navigation, focus movement, narrow viewport layout, and horizontal overflow guards with Playwright.

## [0.44.0] - 2026-09-25

- feat: extract benchmark source materialization. Move registered-folder benchmark CSV generation into the application layer and cover speaker mapping and unassigned-file filtering.

## [0.43.0] - 2026-09-25

- feat: extract benchmark configuration overrides. Move validated dashboard benchmark option handling into the application layer without mutating live configuration, with focused regression tests.

## [0.42.0] - 2026-09-25

- feat: extract source resolution into application layer. Move retained-upload and registered-folder audio source validation out of the FastAPI application factory while preserving path and token safety.

## [0.41.0] - 2026-09-25

- feat: add durable jobs and API security controls. Persist background job progress and outcomes with request correlation, add structured audit events, regression coverage, opt-in CORS and rate limiting, and environment-backed bearer authentication.

## [0.40.3] - 2026-09-25

- fix: Record tab reads coherently and loads a registered source's inventory on entry. The third record mode was labelled 'Kayıt Kaydet', which duplicated the 'Konuşmacı Kaydet' wording while describing something else; it is now 'Çok Konuşmacılı Kayıt' (panel title 'Çok konuşmacılı kayıt', button 'Konuşmacıları Kaydet') and the docs follow. The bulk form only requested a data source's inventory on an explicit select change, so entering the source flow left a pre-selected but full folder summarised as '0 konuşmaci' with the content list hidden; the inventory is now scanned as soon as the flow is entered (deduplicated per source, invalidated when the origin leaves), an unresolved scan reports 'Envanter taraniyor' with submit disabled instead of a confident zero, and the inventory is listed read-only outside 'Listeden sec' with checkboxes only in that mode. .gitignore covers the data-source SQLite sidecars introduced by the 0.40.0 registry port. Regression guards: Playwright test fails on the pre-fix code, plus deterministic unit assertions and the workspace label assertions.

## [0.40.2] - 2026-09-25

- fix: make faiss index typing robust across stub environments. Avoid variable reuse across ivf/hnsw branches and resolve faiss.DirectMap via a defaulted getattr so mypy passes with both the project venv and the pre-push hook's interpreter

## [0.40.1] - 2026-09-25

- maint: reflow formatting across cli, emotion, registry, and tests. Formatting-only adjustments: quote consistency, line-join rewraps, and corrected indentation; no behavior changes

## [0.40.0] - 2026-09-25

- feat: port data-source registry to SQLite. Replace the JSON-file-backed DataSourceRegistry with a SQLite database (WAL + busy_timeout) so multiple uvicorn workers can share it; legacy data-sources.json is auto-migrated (.migrated) or quarantined (.corrupt)

## [0.39.0] - 2026-09-25

- feat: configurable FAISS approximate indices. `search.faiss.index_type` now accepts
  `ivf_flat` (float `IndexIVFFlat` over inner product plus binary `IndexBinaryIVF`) and
  `hnsw` (`IndexHNSWFlat` plus flat binary), alongside the exact `flat_ip` default.
  `search.faiss.nlist`/`nprobe` control IVF clustering; `nlist` clamps to the catalog
  size and rebuilding an empty catalog falls back to a flat placeholder. IVF indices
  enable a hashtable direct map after adding so the persisted sidecar can reconstruct
  vectors on load. The persisted `index_type` metadata field now derives from the
  configured selection, so switching types surfaces `SearchIndexMismatchError` and
  honors `search.on_mismatch`. The FAISS index-type options are exposed in the default
  config and in the settings UI.
- fix: guard the module-level SimHash code cache with a re-entrant lock so concurrent
  API requests cannot race on cache reads/writes (`matching._simhash_cache`).

## [0.38.7] - 2026-09-25

- maint: quality-gate cleanup. CPU affinity probing now dereferences
  `os.sched_getaffinity` through `getattr` so type checking passes on platforms
  whose stubs lack the POSIX-only attribute, and the integration suite's data-store
  assertion uses `int | float` in `isinstance` instead of the tuple form.

## [0.38.6] - 2026-09-25

- fix: model-lifecycle of optional backends. The sherpa-onnx diarizer loads the ONNX
  models once per instance and re-clusters a running pipeline with `set_config` per
  call (a lock protects the shared handle and its clustering updates), instead of
  re-validating the cache and reconstructing the model on every diarize/retry. Silero
  VAD model loading is guarded by a double-checked lock so concurrent requests cannot
  load the model twice. `summarize_scores` reports `unknown`/`uncertain` when a score
  vector is all zero instead of arbitrarily picking the first label with a zero score.

## [0.38.5] - 2026-09-25

- fix: benchmark and API error handling. Unknown-speaker rows that yield no detected
  speaker now count as correctly rejected instead of silently vanishing, scaling runs
  pass their warm-up count through the benchmark call (no more mutating shared config,
  which could race concurrent requests) and reject empty scales, the CLI parses
  `--scales` safely, the JSON batch analyzer accepts string-form `allMetrics`
  ("true"/"false"/"yes"/"on"/"1"), and the API's per-endpoint duplicate exception
  handlers were removed in favor of the single centralized mapping in
  `exception_handlers.py`, which now also surfaces VAD diagnostics on 422 no-speech
  responses.

## [0.38.4] - 2026-09-25

- fix: batch/CLI error handling and plumbing. Directory batch enrollment now honors
  `fixed_channel_index` per file, the CLI dotted-override pre-parser only intercepts
  tokens whose key contains a dot (so `--config=config/base.yaml` and `--output=reports/x.json`
  reach argparse again), `speaker_pattern` without a capture group raises an actionable
  validation error instead of `IndexError`, non-numeric `channel_index` cells raise
  `EnrollmentValidationError`, the old `TypeError` fallback that could re-run enrollment
  and mask genuine internal errors is removed, and `rebuild-index` reports the real
  reference vector count. Adds regression tests for each case.

## [0.38.3] - 2026-09-25

- fix: harden SQLite for concurrent access. The shared database connection now enables WAL journaling and an explicit 5 s busy timeout, and every read-only `mode=ro` connection that inventories or imports the live database carries the same timeout, so data-source stats/import no longer race the write path with "database is locked". Replaces the `__import__("json")` indirection in the repository's config encode/decode with a plain module import. Adds a deterministic test asserting WAL + busy timeout on new databases.

## [0.38.2] - 2026-09-25

- fix: make config fingerprints deterministic and metric thresholds consistent. `compute_fingerprint` now uses SHA-256 instead of the per-process salted built-in `hash()`, so extraction-config fingerprints persisted at enrollment no longer spuriously mismatch after a server restart (the coherence report and library configMismatch flags stopped trusting cross-process values). `apply_calibration` now writes cosine thresholds to the top-level `identification.similarity_threshold` / `verification.similarity_threshold` fields that `profile_for("cosine")` and `threshold_for("cosine")` actually read, making calibrated cosine limits effective (l2/hamming/hybrid profiles were already applied). FAISS centroid hits now apply the configured `l2_transform` exactly like reference hits instead of always scoring as "linear". Regression tests pin the fingerprint algorithm, the cosine calibration write path, and the centroid L2 transform.

## [0.38.1] - 2026-09-24

- maint: Apply ruff formatting to the detected-speaker files. Formatting-only: collapses wrapped HTTPException and generate_unique_speaker_id calls in api/app.py, joins the detected_speaker_clips signature in pipeline.py, reflows the detected-speaker tests in test_api.py, and adds the missing trailing newline in test_playback.py. No behavior change; ruff check, ruff format --check, mypy and the unit/integration suites all pass.

## [0.38.0] - 2026-09-24

- feat: UIfix.md 3.9: accessibility sweep for nested tabpanels, focus return and muted contrast. Drops the nested role=tabpanel from the analysis mode panel (workFormPanel) and the enrollment mode wrapper (en-workFormPanel) so the five workspace panels are the only panels announced; the outer panel keeps its role and the mode aria-controls still resolve. Catalog focus handling: cancelling a rename returns focus to that row's rename button, a completed rename does the same, opening the merge panel moves focus to the source select and closing it returns focus to the merge toggle, so keyboard flow survives the re-render. Player muted fallbacks move from #9fb0c5 to the theme's #a9b9cc (contrast on #07111f measured 8.56:1 -> 9.47:1, comfortably above AA). Note: the original review estimated the old value at ~4.4:1, which measurement disproved. Verified in a browser with a real enrolled speaker.

## [0.37.0] - 2026-09-24

- feat: UIfix.md 3.8: settings section anchors with a two-column field grid, architecture live readiness. Settings: every section gets a stable #cfg-<slug> anchor and a clickable heading link, fields inside a section lay out in a two-column grid on wide screens (single column on narrow), and a hash deep link such as /ui/settings#cfg-arama switches to the category tab that owns the section and highlights it via :target. Architecture: the page now probes GET /ready every 10s and shows a live line with the measured round-trip latency, enabled block coverage (N/M blok etkin) and the active device, turning red when the service is not ready, so the diagram cannot drift from the running pipeline. The new browser test caught a ReferenceError in the first anchor draft that string-level tests could not see.

## [0.36.0] - 2026-09-24

- feat: UIfix.md 3.7: theme toggle exposes aria-pressed and follows the OS preference. The theme toggle now publishes its state as aria-pressed (true = light theme) and a descriptive aria-label, so assistive tech announces the current mode instead of an unlabelled glyph. The page also subscribes to matchMedia('(prefers-color-scheme: light)') changes and follows the OS preference live while no explicit choice is stored; once the operator picks a theme it is persisted and OS changes no longer override it. Verified in a browser for all three cases: toggling flips aria-pressed, a stored choice survives an OS change, and an OS change drives the theme when nothing is stored.

## [0.35.0] - 2026-09-24

- feat: UIfix.md 3.6: job strip polls only while work exists and estimates remaining time. The job strip replaces the fixed 1s setInterval with a self-rescheduling timer that polls every 1s while a job is active and backs off to 5s when idle, so a page left open no longer hits /v1/jobs/active every second; an in-flight request guard prevents overlapping polls and visibilitychange still forces an immediate tick. Adds a linear remaining-time estimate from done/elapsed/total shown as '~2 dk 20 sn kaldı', suppressed until at least one unit completed, when the job is finished, and while paused. Verified in a browser: one poll in 1.5s while idle, fast polling plus the expected ETA once a job is served.

## [0.34.0] - 2026-09-24

- feat: UIfix.md 3.5: workspace restores the last visited tab. The workspace stores the active tab in localStorage (sesatlas-last-tab) and reopens it on a plain reload instead of always falling back to register. Precedence is explicit ?tab= deep link, then the remembered tab, then the default, so links from other pages and legacy /ui redirects keep working. Covered by a Playwright test that switches to catalog, reloads, and asserts a ?tab=coherence deep link still overrides the remembered value.

## [0.33.0] - 2026-09-24

- feat: UIfix.md 3.4: dashboard remembers per-dataset thresholds and compares two runs. Metric, similarity threshold and Top1-Top2 margin are now stored per dataset in localStorage (sesatlas-benchmark-prefs) and re-applied on load and after each run, so applyMetricProfile no longer wipes the operator's choices on every load. Adds a two-run compare view: mark two runs in the history list and a panel shows first -> second for Top-1, known recall, unknown rejection, error rate, RTF, P95 latency, files/s and duration with up/down delta markers (lower-is-better metrics are inverted). Verified in a real browser by a Playwright test covering both the persisted threshold surviving a reload and the compare deltas.

## [0.32.0] - 2026-09-24

- feat: UIfix.md 3.3: batch results get retry-failed-only and a column filter. Extracts the batch request/progress plumbing into buildBatchPost + runBatch so the first run and a retry share one code path. Adds a 'Yalnız hatalıları yeniden dene' button that re-posts only failed rows (resolving original File objects by relative path for folder uploads, sourcePath for stored sources/library) and only appears when those rows can actually be addressed. Adds a 'Sütun filtresi' search box that narrows the table over file name, summary and error text with a live matched/total count and an explicit empty state. Removes a now-redundant one-time wireSpeakerActions call on the batch panel.

## [0.31.0] - 2026-09-24

- feat: UIfix.md 3.2: client-side audio precheck rejects out-of-range files before upload. Enrollment decodes each selected file with AudioContext and caches its duration, showing per-file duration in the file list. Files below audio.min_file_duration_seconds, and files above audio.max_duration_seconds when over_duration_policy is not truncate, are dropped before the upload with a visible rejected count and a named list. Under the truncate policy long files upload with a 'will be truncated' note instead. Limits are read from the live config (no hard-coded seconds), a precheck token discards stale decode passes when the selection or mode changes, and the cache is cleared per mode. Undecodable formats fall through to server-side validation. Covered by a new Playwright test (0.4s file against a 1.0s minimum) and unit guards.

## [0.30.0] - 2026-09-24

- feat: UIfix.md 3.1: settings search box filters fields as you type. Adds an 'Ayarlarda ara' search input to the settings page that matches field labels, dotted config paths and help text. While searching, category tabs hide and matches span every section; the match count is announced via role=status, Escape and the Temizle button reset the query, and an empty result explains itself. Renames the render() array guard to a filter predicate (equivalent behavior, keeps malformed literals from creating stray inputs) and updates the unit/integration assertions accordingly.

## [0.29.3] - 2026-09-24

- maint: UIfix.md 2.1-2.2: base.css token dedup, layering docs, coherence builder note. 2.1: base.css no longer re-declares the :root design tokens (they live only in theme.css); the recommended theme-then-base link order is documented with the !important sweep deferred pending visual QA. 2.2: coherence panel's three inline onclick builders (reEnrollButton, issue merge action, dupcard/mergeAll/mergePair) documented as deferred to a combined CSP pass.

## [0.29.2] - 2026-09-24

- fix: UIfix.md 2.3: Playwright workspace smoke test plus dev dependency. Adds tests/integration/test_ui_smoke.py: boots a real uvicorn server over the demo config, loads /ui/workspace, clicks through all five tabs, checks the enrollment/analysis submit buttons are not stuck disabled, and exercises the player-modal Esc/focus-restore path. Skips when Playwright or a Chromium binary is unavailable. Adds playwright to the dev extra. The new test surfaced a pre-existing display bug: the player modal was a child of #sesatlasPlayer (display:none) so browse() could never show it; the modal is now a separate sibling host element so it renders independently of the bar.

## [0.29.1] - 2026-09-24

- fix: UIfix.md bugs B1-B6: duplicate ids, inline handlers, nav fallback, player focus. B1: bulk inventory counter renamed to en-inventoryCount (en-speakerCount unique). B2: bulk-speakers field auto-shows on inventory error so the retry button renders. B3: catalog script is an IIFE exposing window.sesatlasCatalog with delegated data-action handlers; workspace tab refresh uses sesatlasCatalog.load(). B4: theme nav falls back to parent entry for /ui/benchmark-details. B5: player modal Esc, focus-in, tab trap and focus restore. B6: dead ternary in tools drop handler, trailing junk in config field specs, distinct id for disabled duplicates section, bulk-folder root files skip with a message. Adds deterministic regression tests in tests/unit/test_ui_fixes.py.

## [0.29.0] - 2026-09-24

- feat: Detected-speaker save/match/merge actions for process results. POST /v1/process/enroll, folder-batch retentionToken retention, per-speaker catalog actions in all result views; enrollment apply_hard_filter opt-out for vetted speech slices

## [0.29.0] - 2026-09-24

- feat: Çoklu konuşmacı (process) analiz sonuçlarından konuşmacı kaydetme, eşleşme arama ve birleştirme. Her konuşmacı kartına katalog eylemleri eklendi: **Kataloğa kaydet** (seçili konuşmacıyı otomatik `slug-xxxx` kimliğiyle yeni kişi olarak kaydeder; isteğe bağlı görünen ad), **Birleştir…** (seçili konuşmacıyı kayıtlı bir kişiye ekler — en yakın aday ön seçilidir) ve **Eşleşme ara** (analizin aday listesini gösterir, her aday tek tıkla birleştirilir); eşleşen konuşmacılar tek tık **Referans ekle → kimlik** sunar. Yeni `POST /v1/process/enroll` uç noktası analizi kaynak üzerinden deterministik yeniden çalıştırır (`source`: tekil yükleme belirteci `{token}`, klasör-yükleme satırı `{token, path}`, kütüphane deposu/kayıtlı klasör kaynağı içinde `{path}`), seçili etiketteki konuşma segmentlerini tek kayıt olarak birleştirip `mode=newPerson|existing` ile kataloğa yazar. `existing` modu referans ekleyen birleştirmedir (hiçbir şey silinmez). Klasör yükleme toplu analizleri artık `retentionToken` ile sunucuda kısa ömürlü tutulur (her satır yükleme ağacı içinden `sourcePath` ile çözülür) ve tüm toplu kaynak türleri (klasör, kayıtlı veri kaynağı, kütüphane) satır başına aynı kaydetme eylemlerini sunar. Kayıt kalite kontrolleri (`enrollment.min_total_speech_seconds` aralığı) uygulanır, kayıt seviyesi sert filtre/pencere kuralları uygulanmaz (girdi onaylı konuşma dilimleridir — `EnrollmentService.enroll` yeni `apply_hard_filter` seçeneği kazanır). Bilinmeyen etiket 422, süresi dolmuş belirteç 410 döner; başarılı kayıt sonrası panel katalogu ve konuşmacı listesini yeniler. Docs, birim testleri (oynatma deposu ağaç saklama/temizlik) ve entegrasyon testleri (yeni kişi, mevcut kişi/birleştirme, sert filtre geçişi, belirteç hataları, klasör-yükleme saklama + kayıt uçtan uca, kütüphane yolu kaynağı, yol kaçışı reddi, UI dizesi iddiaları) eklendi.

## [0.28.1] - 2026-09-24

- fix: Kaynaklar sekmesi, `GET /v1/data-sources` içindeki sentetik `library-store` girdisinde `stats` nesnesi bulunmadığı için hiç kaynak listelemiyordu. Kayıt defteri `DataSourceRecord.stats` alanını zorunlu kıldığı hâlde bu sentetik girdi istatistik alanı olmadan yayımlanıyordu; panelin `s.stats.*` erişimi `TypeError` ile tüm `.map()` yürütmesini durdurduğu için tek bir kaynak bile render edilmiyordu (0.27.0'da eklenen sentetik girdinin regresyonu). Yeni `library_store_stats()` yardımcısı kayıt deposu için `fileCount`/`speakerCount`/`totalBytes`/`totalDurationSeconds` biçimini ses başlığı taraması yapmadan (yalnızca dosya yürüyüşü; her istekte ~235 ms'lik `sf.info` taraması yerine milisaniyeler) üretir; birinci seviye klasörler konuşmacı sayılır (`<konuşmacı>/<model>/<dosya>` düzeni) ve depo yoksa sıfırlı sonuç döner. `totalDurationSeconds` bilinçli olarak `0.0`'dır çünkü gerçek değer her kaydı yoklamayı gerektirir. Birim testleri (yeni yardımcı) ve entegrasyon testi (liste sözleşmesi) güncellendi.

## [0.28.0] - 2026-09-24

- feat: Single workspace interface keeps exactly one pipeline path per task (M3). `/ui/workspace` hosts all five task panels in tabs — **Kaynaklar** (data-source inventory), **Kayıt** (shared enrollment widget, default tab), **Analiz** (source-first analysis tools), **Katalog** (speaker catalog) and **Bütünlük** (shared coherence report) — under the new Çalışma Alanı / Dashboard / Sistem / Ayarlar header navigation. Every legacy page is now a 307 redirect into the workspace deep link (`/ui/tools`→`?tab=analysis`, `/ui/data`→`?tab=sources`, `/ui/speakers`→`?tab=catalog`, `/ui/library` maps `register|catalog|coherence` keeping `source`, `/` and `/ui`→plain). Panel scripts were converted to IIFEs scoped to their panel (tools selectors now query `#panel-analysis`, data uses a delegated `data-ds` handler and `ds-status` so the catalog's `status` id stays unique); only the catalog script remains global for its inline handlers. `window.sesatlasWorkspace` exposes `switchTab`/`refreshCatalog`; the player CSS/JS split into `player_css()`/`player_js()` so the page ships no inline `<style>` and the workspace stylesheet (`/ui/workspace.css`) bundles the player + scoped inventory rules. Docs and integration tests (redirect locations, single `status` id, tab markers, workspace JS) updated.

## [0.27.0] - 2026-09-24

- feat: One pipeline path per task across every analysis entry point. New shared `api/analysis.py` owns the analysis contract — the public operation vocabulary (`identify | verify | process | emotion | transcribe`), the worker mapping (`identify => identify_metrics`), metric/multi-metric validation and JSON batch source resolution — so the single-file data-source endpoint, the upload batch, the data-source batch and the library-recording batch cannot drift. `POST /v1/analysis/batch` now also accepts a JSON body (`Content-Type: application/json`) with a `source` spec (`{"type": "data-source", "id"}` or `{"type": "library"}`) for stored sources; the multipart upload path is unchanged. The legacy `POST /v1/data-sources/{id}/process-batch` and `POST /v1/library/process` endpoints are thin aliases through the same validator/resolver. `GET /v1/data-sources` additionally reports the synthetic `library-store` source (enrollment store; `enabled` mirrors `store_reference_audio`), so library recordings are first-class records of the same listing. The tools page posts source/library batch kinds to the unified `/v1/analysis/batch` JSON body instead of the aliases. Docs, unit tests (deterministic contract tests) and integration tests (JSON batch for both kinds, validation, traversal, synthetic source) updated.

## [0.26.3] - 2026-09-24

- fix: Library kayıt bileşeni veri kaynaklarını ve konuşmacı listesini doğru yanıt alanından çözüyor; Kütüphane varsayılan sekmesi Kayıt ve Araçlar sayfasında görünür "Konuşmacı kaydet" girişi. Kayıt bileşenindeki iki çözümleme hatası düzeltildi: `loadDataSources` `data.items` yerine `data.sources` okur (artık "Kayıtlı veri kaynağı" açılır listesi ve Veri Kaynakları → "Kayıt" derin bağlantısı `?tab=register&source=<id>` çalışır) ve `loadSpeakers` `data.items` yerine `data.speakers` okur (yan panel, otomatik tamamlama ve mevcut kimliğe referans ekleme senaryosu düzelir; mevcut konuşmacılar artık yanlışlıkla yeni kişi olarak açılmaz). `/ui/library` sekme verilmezse varsayılan olarak **Kayıt** sekmesini açar (statik `aria-selected`/`tabindex` da güncellendi); önceki varsayılan Bütünlük'tü. `/ui/tools` girişine Kütüphane Kayıt sekmesine bağlanan "Konuşmacı kaydet" eylemi eklendi. Docs ve integration testleri yeni davranışa göre güncellendi.

## [0.26.2] - 2026-09-24

- maint: Legacy pages consume shared theme chrome. data, dashboard, architecture, benchmark ve config sayfaları artık kendi :root/body/header/nav stillerini ve statik <header> işaretlemesini taşımıyor — tema tamamen theme.css/theme.js tarafından sağlanıyor (theme.js header'ı yoksa oluşturuyor). config sayfasının başlığı (Ayarlar) main'e taşındı. theme.css'e eksik genel kurallar eklendi: *{box-sizing:border-box}, body margin:0 ve font-family (sayfalardaki kopya kaldırıldığı için global sağlanıyor). Her sayfa 200 servis ediliyor, HTML'de statik header kalmadı.

## [0.26.1] - 2026-09-24

- maint: Tools page uses shared.js helpers; one summary source for batch rows. tools.py artık shared.js'in sesatlasDollar/sesatlasEsc/sesatlasRequest yardımcılarını kullanıyor (yerel $, escapeHtml ve parseResponse kopyaları silindi). batchSummary+overviewText ikilisi tek summarizeRow'a birleşti: hem tablo hücresi hem CSV aynı kaynaktan türetilir.

## [0.26.0] - 2026-09-24

- feat: Inline batch progress with pause/stop-aware jobbar. Toplu kaynaklarda (dosya/klasör, veri kaynağı, kütüphane) sonuç kartı artık iş sürerken sahada görünür: sesatlasRunWithProgress ile iş şeridi aynası (faz, dosya/ilerleme, süre, hata sayısı) #batchProgress panelinde akar, #batchResults aria-busy olur, toplu iş hataları tek-dosya sonuç bölmesi yerine toplu kartta gösterilir. Tek dosya akışı değişmedi; ortak yardımcı yüklenmezse sade fetch geri dönüşü vardır.

## [0.25.3] - 2026-09-24

- fix: Light theme: theme the Tools source cards, file checks and choices. theme.css artık açık temada Tools sayfası öğelerini de tema simgeleriyle boyar: .source span muted, .file-check surface-input arka planı, .choices yarı saydam surface-input; koyu temada görsel fark yok (değerler aynı simge değerleri).

## [0.25.2] - 2026-09-24

- fix: Tools source switch: honor selection state, keep skip warning. setFiles artık 'Desteklenmeyen dosya türleri atlandı.' uyarısını clearMessage'dan sonra gösteriyor (önce siliniyordu). setSource, kaynak değişiminde seçim durumunu hizaya getiriyor: upload'a geçerken seçim tek dosyaya iner, source/library için dosya listesi gizlenir ve liste her geçişte yeniden çizilir.

## [0.25.1] - 2026-09-24

- fix: fix Folder batch: one relative_paths entry per file. Toplu dosya/klasör kaynağı relative_paths'i FormData'ya tek bir dizi olarak ekliyordu (virgülle birleşik tek alan); sunucu len(audio_files) != len(relative_paths) görünce 422 dönüyordu. Artık her dosya için ayrı alan eklenir. Yeni entegrasyon testi: virgülle birleşik değerle 422 beklenir.

## [0.25.0] - 2026-09-24

- feat: Araçlar ekranı kaynak-önce akışa geçti. Kullanıcı önce ses kaynağını seçer
  (**Tek dosya** / **Toplu dosya-klasör** / **Veri kaynağı** / **Kütüphane**), sonra işlemi
  (identify/verify/process/emotion/transcribe). Tek dosya tekil sonuç üretir; diğer kaynaklar
  dosya başına sonuç tablosu + genişletilebilir detay + CSV dışa aktarma sunar (0.24.0
  backend uçları: `/v1/analysis/batch`, `/v1/data-sources/{id}/process-batch`,
  `/v1/library/process`). Veri kaynağı klasörlerini ve kütüphane referans kayıtlarını çoklu
  seçim listeleri (Tümünü seç / Seçimi kaldır) sürer; kütüphane kaynağı, referans saklama
  kapalıyken durumu bildiren bir açıklamayla devre dışı kalır.

## [0.24.0] - 2026-09-24

- feat: toplu analiz altyapısı. `POST /v1/analysis/batch` (multipart), `POST /v1/data-sources/{id}/process-batch` ve `POST /v1/library/process` uçları beş işlemi de (identify/verify/process/emotion/transcribe) dosya başına `{total, completed, failed, results}` satırlarıyla koşturur; per-dosya hatalar satır olarak `ERROR` döner ve tek ağır iş slotunda `phase=upload → analyze` ilerlemesiyle (checkpoint, duraklat/durdur) çalışır. Toplu döngü, job slotunu her dosya için bir kez yakalayan yol yerine executor'ı doğrudan çağırır.
- feat: `GET /v1/library/recordings` — `enrollment.store_reference_audio` açıkken kataloğun saklanan referans kayıtlarını (kişi → `sha256(kimlik)[:24]/model/…` dosyaları) listeler; kapalı/boşsa `storeReferenceAudio: false` ve boş liste döner. İş şeridi `analyze` aşaması ("Sesler analiz ediliyor") etiketi kazanır.

## [0.23.6] - 2026-09-24

- fix: give hybrid retrieval a zero-evidence default and aggregate each score matrix
  once. `hybrid_retrieval_score` now returns `0.0` (instead of `None`) when both the
  cosine and Hamming means are missing, so a speaker the ANN index missed still
  enters the candidate pool at the bottom and is cut by `max_candidate_speakers`
  instead of vanishing. `score_speaker` computes the top-m reference aggregation
  once per metric and reuses it for both the returned evidence and the per-metric
  components instead of aggregating the primary metric twice.

## [0.23.5] - 2026-09-24

- maint: delete the orphaned `docs/assets/mermaid-diagram.svg`. The file had no
  consumers anywhere in the repository and its content was stale, so it is removed
  instead of documented.

## [0.23.4] - 2026-09-24

- fix: replace `audioop` with a bit-exact numpy G.711 codec. The new
  `speaker_recognition.utils.g711` module provides vectorized `lin2alaw`/`alaw2lin`
  and `lin2ulaw`/`ulaw2lin` converters that reproduce CPython's Sun/SoX g711
  reference tables exactly (verified exhaustively against `audioop` over all 65536
  int16 samples and all 256 code bytes). `scripts/make_telephone_variant.py` now
  uses this codec instead of `audioop`, removing the last Python 3.13 import
  blocker. Unit tests embed audioop-derived reference vectors so they keep passing
  on 3.13, and cross-check `audioop` when it is importable.

## [0.23.3] - 2026-09-24

- maint: deduplicate the model provider lists into a shared catalog.
  `scripts/model_catalog.py` is the single source of truth for provider names
  (`MODEL_PROVIDERS`), the SER profile subset (`SER_PROVIDERS`) and the reviewed
  default snapshot revisions (`DEFAULT_REVISIONS`). `install_project.py` derives
  `MODEL_NAMES` and the `ser` group from it, and `download_models.py` builds its
  argparse `choices` and the `all`/`ser` selections from it, so validation and
  download lists can no longer drift apart.

## [0.23.2] - 2026-09-24

- docs: consolidate `docs/reviews/` and `docs/design/` into a single what-to-do list. All
  remaining open items from the three review summaries (expert review, software quality plan,
  voice engineering) and the five design notes (call-center robustness, config decisions, search
  matching, VAD/embedding research, voice profiling) now live in the root `todo.list`; completed
  findings and stale research are pruned. Crucial content was migrated first: the config design
  decisions moved into `configuration-profiles.md`, the SimHash thread-safety lesson into
  `lessons-learned.md`, and the search/call-center open items into `known-limitations.md` with
  its intro rewritten to no longer depend on the deleted review files. Cross-references in the
  docs README, benchmark-and-datasets and CONTRIBUTING were updated, and the expired 0.23.1
  todo entry was dropped. A dedicated `docs/reviews/` / `docs/design/` layout is no longer used.

## [0.23.1] - 2026-09-24

- fix: load helpers synchronously so GUI wiring always runs. Tab and drop-zone helpers (sesatlasTabs, sesatlasDropKeys, sesatlasEsc/Request/Request-free helpers) moved out of the deferred theme.js into a new synchronous /ui/shared.js loaded before the deferred theme.js on every page, so inline page wiring that ran during HTML parse could no longer race the deferred bundle and silently no-op under the guard. Dropped the if(window.sesatlasTabs)/if(window.sesatlasDropKeys) guards on the Tools, Library and enrollment wiring so they always attach; theme.js no longer redefines the moved helpers.

## [0.23.0] - 2026-09-23

- maint: consolidate the GUI stylesheets and trim redundant navigation copy. The
  Library and Tools pages no longer inline their own ~80-line layout block; they
  link `/ui/base.css` (shared layout) plus `/ui/library.css` or `/ui/tools.css`
  (page-specific rules) before the existing `/ui/theme.css` override layer, and
  neither page ships an inline `<style>` block any more. A selector-set
  comparison run during the change confirmed every rule each page used to
  inline is still present, so no page lost styling. The Tools page's duplicate
  three-link quickbar was removed (the shared header navigation already links
  the Library tabs), the Library and Tools lead paragraphs were shortened, and
  deep-linking to an unknown or disabled data source now reports it instead of
  silently falling back to the first source.

## [0.22.0] - 2026-09-23

- feat: make the GUI keyboard- and screen-reader-usable. All tab strips (Library
  tabs, registration modes, analysis tools) now carry real tab semantics —
  `role=tab/tabpanel`, `aria-selected`, `aria-controls`/`aria-labelledby`, a roving
  `tabindex` and `ArrowLeft`/`ArrowRight`/`Home`/`End` navigation that moves focus
  on keyboard selection — driven by a shared `window.sesatlasTabs` helper in
  `theme.js` whose behaviour is covered by a behavioural harness. The file drop
  zones became focusable buttons that open the file picker with `Enter`/`Space`
  (previously keyboard users had no way to choose a file), progress panels stopped
  being live regions so per-tick re-renders no longer spam announcements, and
  state changes are announced once through a dedicated `role=status` region.
  Validation errors use `role=alert`, and focus moves to the result on completion
  or to the message on failure.
- fix: inline validation messages were never visible. `.message` was declared
  `display:none` with no `.error`/`.info` override in any stylesheet, so the
  "select a file first" and similar prompts silently did nothing; the shared theme
  now renders both variants.

## [0.21.0] - 2026-09-23

- feat: make bulk registration predictable before it starts. The registration form
  now renders a pre-flight summary (speaker and file counts, total size, scope and
  the first eight identities for uploaded folders, all speakers, "first N", an
  explicit selection or GSM phones) and asks for confirmation before a bulk run.
  Submitting is blocked while the inventory is loading, after an inventory error,
  or when "select from list" has no selection, and the submit button is disabled
  during the scan.
- The speaker picker is no longer a bare multi-select: a search box, "select all" /
  "clear", a live selected/total counter and a scrollable checkbox list replace it,
  and the GSM phone list gains the same controls. Inventory requests show an
  explicit "scanning" state and offer "retry" on failure.
- The file list now shows the total size, the number of speaker folders, each
  file's relative path, a per-file remove button, and reports how many unsupported
  files were skipped instead of dropping them silently. A behavioural harness
  verified the plan maths (including the directory-prefix rule) and the confirm gate.

## [0.20.0] - 2026-09-23

- feat: add a global job strip with pause/stop controls on every page. A sticky strip
  injected by `theme.js` polls `GET /v1/jobs/active` once per second and shows the
  phase label, percentage, elapsed time and current file for whichever heavy job is
  running, so switching pages or tabs can no longer hide the controls of an active
  enrollment. Job snapshots gain a `controllable` flag that is true only for jobs
  whose loop calls `JobHandle.checkpoint`, so the strip never offers pause/stop for
  operations (such as benchmarks) that cannot act on them and says so instead. The
  strip's controls are disabled during the upload phase, reused across ticks so
  clicks are not lost, and surface control errors in place with Turkish messages.
  The Library registration panel now only mirrors progress and points at the strip;
  its duplicate control markup and `.jobctl` styles were removed (the styles moved
  next to the shared job bar in `theme.css`).

## [0.19.0] - 2026-09-23

- fix: make long-running enrollment progress honest and quick settings safe.
  Job snapshots gain a `phase` field naming the counted unit; `/v1/enrollment/batch`
  reports `phase=upload` while files are received and switches to `phase=enroll` for
  speakers, so the progress bar no longer jumps backwards when the unit changes. The
  shared job bar labels each phase and stops showing the stale-progress hint while a
  job is paused or cancelled. Pause/stop controls are disabled with an explanation
  during the upload phase, where no checkpoint can be reached yet. The Library quick
  settings panel now states that the hard-filter is a global application setting,
  locks itself while a heavy job is active, reverts fields to the persisted values
  when a save fails or the configuration cannot be loaded, exposes its status as a
  live region, and clears success messages automatically. `JOB_BUSY` and
  `JOB_CANCELLED` details are surfaced in Turkish.

## [0.18.0] - 2026-09-23

- feat: add pause/stop controls for long-running enrollment jobs. `JobHandle` gains
  `checkpoint()`, `pause()`, `resume()`, `stop()` and a snapshot `state` field
  (`running|paused|cancelled`); new `POST /v1/jobs/pause|resume|stop` endpoints drive the
  single-slot job. A stopped job's next checkpoint raises `JobCancelledError`, mapped to
  `409 JOB_CANCELLED`. `/v1/enrollment/batch` offloads the synchronous enrollment loop to a
  worker thread, and every bulk path (batch upload, data-source folder/GSM/SQLite,
  `gsm-enroll`) checkpoints between items; completed items stay in the catalog on stop.
  The Library › Kayıt progress bar shows Duraklat/Devam/Durdur buttons and the shared job
  bar renders a paused/cancelled badge.

## [0.17.0] - 2026-09-23

- feat: add per-operation record-filter quick settings to Library › Kayıt. The shared
  registration widget (`ui/enrollment.py`) gains a "Hızlı ayarlar" card that adapts to the
  selected mode: Konuşmacı Kaydet and Toplu Kayıt (multi-recording operations) show a single
  "Sert kayıt filtreleme" toggle plus editable presets (`enrollment.hard_filter_min_seconds`
  default 120, `enrollment.hard_filter_tail_seconds` default 60); changes are persisted through
  `POST /v1/config/save` so the extraction-fingerprint and coherence model stays consistent.
  Register mode keeps its own diarization-based flow.

## [0.16.1] - 2026-09-23

- maint: reformat four files that failed the pre-push ruff format gate. Apply `ruff format` to
  `enrollment/coherence.py`, `ui/library.py`, `ui/tools.py` and `tests/unit/test_coherence.py` so
  the `.githooks` pre-push quality gate passes; the catalog literals embedded in `ui/library.py`
  remain byte-identical to their ground-truth extracts.

## [0.16.0] - 2026-09-23

- feat: split the single user page into Tools, Library and a shared registration widget. The old
  `/ui` page becomes `/ui/tools` (identify, verify, multi-speaker, emotion, transcribe) with `/`
  and `/ui` redirecting there and a quickbar into the new `/ui/library` page. Library hosts three
  tabs — Kayıt (batch/single enrollment plus "Kaydı Kaydet" recordings) via the shared
  `ui/enrollment.py` widget, Katalog (the former `/ui/speakers` page, which now redirects to
  `/ui/library?tab=catalog`) and Bütünlük (default tab) consuming the same `GET /v1/coherence`
  report; `?tab=register&source=<id>` deep-links Veri Kaynakları'ndaki "Kayıt" into the
  registration tab with that source preselected. `ui/user.py` and `ui/speakers.py` are deleted;
  theme.js nav, integration tests and docs are updated to the new routes.

## [0.15.0] - 2026-09-23

- feat: add a shared catalog-coherence report. A new `enrollment/coherence.py` service builds one health report — config-fingerprint mismatches, duplicate clusters/suggestions (reusing the dedup matcher), thin speakers and per-model coverage — consumed identically by the library Bütünlük tab and simple queries through `GET /v1/coherence` (`checks` and `minActiveReferences` query params select what runs). `GET /v1/speakers/config-status` and `GET /v1/speakers/duplicates` become thin wrappers over the same report so every caller sees consistent data.

## [0.14.0] - 2026-09-23

- feat: auto-detect native thread budgets and drop the --workers run argument. detect the container CPU/memory budget from cgroup v2/v1 and CPU affinity (speaker_recognition.resources), apply the detected thread ceiling as OMP/OPENBLAS/MKL/NUMEXPR env before NumPy loads (api/__init__), add typed api.thread_budget for pinning inference children (SubprocessExecutor._child_env), report cpuBudget/memoryBudgetMb/threadBudget on /v1/version, remove the --workers 1 argument from all run commands (uvicorn defaults to a single process), and document the resource budgets in the architecture/API docs.

## [0.13.4] - 2026-09-23

- maint: normalize module contract versions to 0.x and gate major bumps. Map ALGORITHM_VERSIONS from 1.0.0/2.0.0 to pre-release 0.x (matching derives 0.{SCORING_VERSION}.0 while SCORING_VERSION stays an internal revision), refuse a major bump unless SESATLAS_APPROVE_MAJOR=1 is set, document the pre-1.0 MAJOR-stays-0 policy in README/CONTRIBUTING/AGENTS/PR template, and drop the duplicate 0.13.0 changelog entry.

## [0.13.3] - 2026-09-23

- docs: prune stale reviews and consolidate open items. Delete the superseded folderStructure review, record the deliberate layout and non-merge decisions in architecture, add docs/known-limitations.md as the single open-item register, and move the calibration/verification matrix into the benchmark docs. Remaining review files keep only a concise implementation summary and point at the canonical documents.

## [0.13.2] - 2026-09-23

- docs: update module paths in docs after source layout compaction. point docs/README.md and docs/architecture.md at the consolidated layout: pipeline.py and identification.py replace the old packages, and the web-UI assets now live in the top-level ui/ package (api stays runtime-focused). Review docs under docs/reviews/ are left as historical records.

## [0.13.1] - 2026-09-23

- maint: compact source layout per folderStructure review. consolidate over-split layout: web UI assets move from api/*_ui to a top-level ui/ package so api stays runtime-focused; pipeline/ and identification/ packages merge into single root modules; vad, diarization and emotion factories fold into package __init__ files; config fingerprint folds into config.models; enrollment aggregation+sub_centers merge into centroids; management/dedup moves into enrollment; benchmark metrics fold into runner. Domain/API layering kept (exception_handlers, embedding factory+registry, audio_player vs playback stay split).

## [0.13.0] - 2026-09-23

- feat: speaker-tab duplicate cross-check feeding the merge tool. A new `speaker_management` config section (`dedup_enabled`, `duplicate_score_threshold` default 0.95, `suggestion_score_threshold` default 0.80, `dedup_metric` default auto → `search.metric`, `dedup_top_k` default 20) drives `management/dedup.py`: every active speaker with references is queried against the existing search backend (shared `score_speaker` scoring), directional scores are symmetrized, pairs at or above the duplicate threshold are unioned into connected components and pairs between the thresholds become manual-merge suggestions, always selecting the most-referenced speaker as the canonical target. `GET /v1/speakers/duplicates` returns the clusters and suggestions together with thresholds, metric and catalog size; `POST /v1/speakers/duplicates/auto-merge` (optional `{canonicalIds: [...]}` filter; 503 when disabled) merges every cluster through the existing `merge_speakers` flow — references moved (identical audio de-duplicated), active sets re-selected and centroids recomputed per model, one search-index rebuild at the end. The speakers page gains a "Yinelenenleri bul…" panel with per-group and merge-all actions plus sub-threshold per-row merge suggestions, and the settings page gains the five `speaker_management` fields under a "Konuşmacı yönetimi" group.

## [0.12.0] - 2026-09-23

- feat: register recording speakers as personas. `enrollment.register_recordings_split` (default false) feeds each recording diarized personas through `EnrollmentService.enroll_recording`; persona ids are derived deterministically (`544111_s1`, `544111_s2`, … via `registration_id_suffix`, default `_s`) unless the recording yields a single speaker, which registers under the plain recording id. Personas are ranked by speech duration and capped by `registration_max_personas` (default 4); personas below `registration_min_persona_speech_seconds` (default 2 s, combined with `min_reference_speech_seconds`) are reported `SKIPPED`. Re-registration reuses existing persona ids owned by the same recording (references are appended) and gives a colliding id that belongs to an unrelated recording a unique `-xxxx` suffix; centroid aggregation stores no reference rows so the deterministic id pattern itself records ownership there. `registration_split_analysis` (`tail` reuses the hard-filter window; `full` analyzes the whole recording) is independent of `hard_filtering`. Split analysis is gated by `diarization.max_stream_seconds`; with diarization off the recording registers as a single plain-id speaker. Registration is available everywhere: `POST /v1/enrollment/recording` (multipart), CLI `register-recording <files…>` (folder walk included), the user UI "Kaydı Kaydet" mode, `enroll-gsm --split` / `POST /v1/enrollment/gsm-enroll` with `split: true`, and the data-sources GSM enroll flow (`gsmMode: "split"`, per-recording `{phone}_{stem}` ids with one index rebuild at the end). Diarization post-processing (VAD intersect + overlap resolution) is shared between the pipeline and enrollment (`diarization/postprocess.py`), and the settings page gains the five new Enrollment fields.

## [0.11.0] - 2026-09-22

- feat: add an opt-in hard filtering toggle for speaker registration. `enrollment.hard_filtering` skips recordings shorter than `hard_filter_min_seconds` (default 120 s) and analyzes only the last `hard_filter_tail_seconds` (default 60 s) of every kept recording, so tele-secretary/robocall announcements that open a call are eliminated and real human speech is targeted. The enrollment pipeline builds its own preprocessor from `EnrollmentConfig.effective_audio_config`, leaving analysis on full files untouched; an explicit analysis window now takes precedence over the max-duration policy so long recordings are read from their true end instead of being rejected. The effective tail window is reflected in the extraction fingerprint, and the settings page gains the three Enrollment fields.

## [0.10.1] - 2026-09-22

- fix: isolate native inference in a supervised subprocess so a segfault/CUDA abort in the native stack (sherpa-onnx, onnxruntime, ctranslate2) can never terminate the API worker mid-request (`net::ERR_EMPTY_RESPONSE`). Analysis endpoints (`/v1/identify`, `/v1/verify`, `/v1/process`, `/v1/diarize`, `/v1/emotion`, `/v1/transcribe`, `/v1/embed`, data-source `/process`) now run through an `InferenceExecutor` — `SubprocessExecutor` (default, config `api.inference_executor=subprocess`) spawns `api/inference_worker.py` with a config snapshot and maps outcome: result, known domain errors (422/503), hard crash (`503 INFERENCE_CRASH`) and timeout (`504 INFERENCE_TIMEOUT`, `api.inference_timeout_seconds`, default 600), correlated via `X-Request-ID`; deterministic tests and environments that cannot spawn children keep `inline` mode (demo profile). Analysis is serialized through the single-slot `JobManager` like enrollment. Add `diarization.max_stream_seconds` (default 0 = unlimited) so streams longer than the cap skip full-file diarization and fall back to VAD segments with a note in `processing.warnings`; `ProcessingResult` and `/v1/process` payload gain `warnings`. `api/__init__.py` now loads `app` lazily so the worker never constructs the FastAPI app.

## [0.10.0] - 2026-09-22

- feat: gate fake providers behind a demo profile. Add config/demo.yaml (extends base.yaml) that switches VAD, diarization, embedding and emotion to their deterministic fake providers so the whole pipeline runs without model weights; remove the fake option from the config settings page selects and model-defaults map while keeping it valid in typed config validation for tests and the demo profile; document config/demo.yaml in README and docs/configuration-profiles.md.

## [0.9.10] - 2026-09-22

- maint: remove dead code and fix gsm job-manager leftover. Delete unwired modules (api/state.py, api/routers/config.py, api/ui_common.py, utils/timing.py), unused helpers (format_gsm_speaker_id, temp_batch_upload, job_context, rebuild_search_index) and gsm_analysis_options; drop the stray job_manager.finish() from the gsm-analyze endpoint; expose FaissSearchBackend.index_counts() and a public set_catalog so search/factory.py stops touching private index state; and rename the data-source test helper that returned a dict so pytest no longer warns.

## [0.9.9] - 2026-09-22

- test: canonicalize logo asset and enforce packaging in install test. Document that the packaged _assets/sesAtlas.jpeg is the web-optimized rendition of the canonical assets/logo/sesAtlas.jpeg (the wheel build deliberately uses no force-include) and extend the install test to require the packaged copy to stay no larger than the canonical source.

## [0.9.8] - 2026-09-22

- fix: settings page could not be saved — a missing comma between the `enrollment.store_reference_audio` and `enrollment.gsm_use_channel_sides` field specs made the browser treat the following spec as an index, leaving a bare string spec that rendered a stray input with `data-path="H"`; `readForm()` then sent `{"H": ""}` and `POST /v1/config/save` failed with `extra_forbidden` at `loc: ["H"]`. The comma is restored, `render()` skips non-array specs, `readForm()` only writes dotted config paths, and regression tests assert the settings script stays well-formed and every rendered field maps to a real `ApplicationConfig` leaf.

## [0.9.7] - 2026-09-22

- maint: record the one-version-per-commit rule (each commit increments instead of reusing the current version) and the unrelated working-tree preservation rule in AGENTS.md, and adopt the reorganized .gitignore. Bump to 0.9.7.

## [0.9.6] - 2026-09-22

- docs: document that audio file limits (`min_file_duration_seconds`/`min_file_size_bytes`/`skip_policy`, `max_duration_seconds`/`over_duration_policy`, `analysis_window_origin`/`analysis_window_seconds`) are registration-only and describe the per-record warning + skip + continue enrollment flow in the audio, enrollment, call-center design, and configuration-profile docs; update the config UI audio field hints accordingly. Bump to 0.9.6.

## [0.9.5] - 2026-09-22

- fix: registration skips and reports individual records that fail audio conditions instead of failing the whole speaker. Unreadable, too-short, oversized, clipped, or no-speech files are logged and surfaced as warnings on the enrollment result (`EnrollmentResult.warnings`), and the run continues with the remaining records. The whole-run guards (usable speech present, total speech within `min_total_speech_seconds`/`max_total_speech_seconds`) still apply.

## [0.9.4] - 2026-09-22

- fix: scope audio file limits to speaker registration. Skip rules (`min_file_duration_seconds`, `min_file_size_bytes`, `skip_policy`), the over-duration policy (`max_duration_seconds`/`over_duration_policy`), and the analysis-window crop (`analysis_window_origin`/`analysis_window_seconds`) now apply only when a speaker is enrolled. Benchmark, single inference, and emotion analysis process the full file without these gates, so a short, oversized, or silent record can no longer abort a benchmark run or fail an inference request. Channel handling stays shared.

## [0.9.3] - 2026-09-21

- maint: apply ruff formatting across the codebase. Normalize all Python sources, tests, and the tracked plan document to the ruff formatter so the pre-push and CI format gate passes.

## [0.9.2] - 2026-09-21

- maint: harden git hooks and quality workflow, consolidate default config. commit-msg and pre-push hooks share robust Python discovery; pre-push reads refs from stdin, skips on ref deletion, and lets SKIP_CREDENTIAL_CHECK bypass the credential gate. The quality workflow targets Python 3.12 and adds a ruff format check; the PR template and README are refreshed. base.yaml fixes the contradictory mono + prefer_channel_separation default (channel_mode auto now), replaces the 0 analysis-window sentinel with a null/whole-file semantic (config schema and preprocessor updated to match), and the callcenter/docker profiles drop overrides that duplicate base.

## [0.9.1] - 2026-09-21
- maint: reorganize repository layout, add MIT LICENSE and CHANGELOG, track the model manifest, and drop platform-specific cache-clean scripts in favor of `make clean`.

## [1.0.2]
- fix: wire helpers and use temp_upload_file

## [1.0.1]
- fix: deduplicate API and UI code

## [1.0.0]
- release: consolidate config to base+docker with CLI overrides

## [0.21.0]
- feat: GSM filename direction detection is now the default

## [0.20.0]
- feat: spread sampling for multi-file GSM enrollment and system requirements

## [0.19.0]
- fix: move .hidden CSS rule to end of stylesheet to fix enrollment modal
- feat: integrate GSM folder layout into data sources with auto-detect and enroll UI

## [0.18.0]
- feat: add GSM stereo folder channel analysis and enrollment

## [0.17.0]
- feat: store embedding extraction config and warn on profile mismatch

## [0.16.1]
- maint: align mypy check target with runtime Python 3.12
- fix: fix mypy Optional narrowing errors in hybrid candidate scoring
- maint: pre-push on local

## [0.16.0]
- feat: overhaul speaker management with bulk actions, merge and model provenance

## [0.15.1]
- fix: repair dashboard benchmark trigger and progress reporting

## [0.15.0]
- feat: add benchmark run delete/restore with undo in dashboard

## [0.14.0]
- feat: unify hybrid candidate scoring across search backends

## [0.13.0]
- feat: improve search matching accuracy with hybrid scoring, weighted aggregation, and score calibration

## [0.12.0]
- feat: report resolved per-component devices in version endpoint

## [0.11.1]
- fix: cover slow job phases and idle waits in progress reporting

## [0.11.0]
- feat: add live job progress tracking for heavy operations

## [0.10.1]
- fix: rebuild stale FAISS index over empty catalog automatically

## [0.10.0]
- feat: add speaker catalog management screen and reference controls

## [0.9.0]
- feat: add call-center robustness options
- feat: add one-click speaker pattern examples to data sources UI

## [0.8.1]
- fix: fix player guard so sesatlasPlayer initializes on UI pages

## [0.8.0]
- feat: add reusable audio player and record playback in GUI
- feat: add speaker id patterns for session-style folders

## [0.7.1]
- test: fix stereo diarization regression test
- fix: workflow version_policy

## [0.7.0]
- feat: add selectable sub-center speaker profiles
- feat: add benchmark run details page and failure diagnostics

## [0.6.3]
- test: add repeatable coverage reporting

## [0.6.2]
- docs: update gitignore
- docs: document index mismatch recovery
- docs: todo update

## [0.6.1]
- fix: satisfy serializer style gate
- fix: modernize serializer isinstance check

## [0.6.0]
- feat: harden VAD level handling
- feat: add data source browser and settings-managed API security

## [0.5.2]
- fix: publish expert review fixes

## [0.5.1]
- fix: resolve expert review findings
- fix: stabilize Ruff package classification
- test: make version assertion release-safe
- fix: finalize direct src CI compatibility

## [0.5.0]
- fix: repair direct src packaging and CI typing
- feat: expose synchronized runtime versions

## [0.4.2]
- fix: unify light and dark UI surfaces

## [0.4.1]
- test: expand deterministic coverage

## [0.4.0]
- feat: add optional Turkish transcription

## [0.3.0]
- feat: display official project logo

## [0.2.1]
- docs: add repository agent guidance

## Earlier development
- Merge remote-tracking branch 'origin/dev' into dev
- Merge branch 'main' into dev
- speaker_recognition fodler removed
- logo added
- agentic, STT, test coverage, GUI fix
- fix: align quality workflow with pyproject dependencies
- refactor: use pyproject as dependency source
- refactor: introduce hierarchical configuration profiles
- feat: edit and browse data source paths
- fix: apply engineering review findings
- refine config, refine dependecy
- feat: unify voice data source workflows
- quality check added
- veri kaynakları revize
- feat: expand dashboard data management and matching UI
- new task; data source, config refinement, bugfix
- docs: add quick install and upgrade guide
- feat: add hybrid speaker matching and emotion analysis
- build: bootstrap dependencies and offline models
- duygu analizi ekleme görevi
- feat: add live audio architecture and benchmark dashboard
- sistem diagramı todo'ya eklendi
- Release SesAtlas 0.2.0 (#3)
- feat: add bulk enrollment to web UI
- feat: check GitHub credentials before push
- docs: document dev synchronization after squash
- Merge remote-tracking branch 'origin/main' into dev
- docs: document semantic version workflow
- Expand enrollment workflows and runtime compatibility (#2)
- chore(release): bump version to 0.2.0
- feat: add automated semantic versioning
- Add SesAtlas development quality gate (#1)
- feat: expand enrollment and runtime compatibility
- Add SesAtlas development quality gate
- todo list added
- Initial modular speaker recognition PoC
