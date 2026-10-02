# REST API, web interface and configuration

## Persistent background jobs

Heavy analysis, enrollment and bulk jobs are stored as a job record in the SQLite table at
`data/database/jobs.db` (next to the speaker database): `jobId`, `requestId`, state,
progress and an error snapshot. The active job is read through `GET /v1/jobs/active`, recent
jobs through `GET /v1/jobs` and a single job through `GET /v1/jobs/{jobId}`. For jobs
started with the `X-Request-ID` header, the job snapshot carries the same `requestId` as
its correlation key. Pause, resume and cancel run on the existing controls; the persistent
state of a cancelled job is reported as `cancelled`, of a failed job as `failed`. When a job
finishes, the `completed` state and, when available, the last error message are stored;
audio, embedding or identity data is never written to the snapshot.

The `sa_app.api.audit` logger additionally writes every HTTP request as a JSON audit
record: `requestId`, method, path, status, duration and, when present, the `jobId` fields
correlate with `X-Request-ID`. Records contain no request/response body, audio, embedding or
identity data.

With `api.auth_required` on, `/v1/*` requests are protected with an
`Authorization: Bearer ...` header. The same protection middleware covers `/ui/*` pages
today; there is no separate session-cookie flow for the browser at this stage. The token is
read from the environment variable named by `api.auth_token_env` and is not stored in the
YAML. `/health`, `/ready`, OpenAPI and docs paths stay public.

When `api.cors_origins` is filled, CORS response headers are added only for the listed
origins. When `api.rate_limit_requests` is greater than zero, a per-IP windowed request
limit applies; `OPTIONS` preflight requests are not counted, and the limit response is
`429 RATE_LIMITED` with a `Retry-After` header. The default values keep these controls off
in development/demo mode.

## Web screens

The web server now uses Jinja2 templates and packaged static assets for the operator flow.
Big navigation links are normal server-side page requests; HTMX is used only for small
inventory/partial updates. Pico CSS, HTMX and Alpine.js load from pinned-version CDN links.
There is no Node.js or frontend build step.

### Left sidebar (primary navigation)

Primary navigation is a vertical **left sidebar** between the header and the content in
`base.html`. The panel lists ten links and is generated from the `_NAV_ITEMS` dictionary in
`ui.py`; the template does not write its own links, so the panel and the routes cannot drift
apart. Each row shows an inline SVG icon together with the visible text label — the icon
does not carry meaning on its own.

| Panel entry | Target |
|---|---|
| Workspace / Sources / Enroll / Analyze / Jobs / Catalog / Management | the `/ui/...` screens |
| Source analysis | `/ui/source-analysis` |
| Speech-to-text | `/ui/analyze?operation=transcribe` |
| Emotion | `/ui/analyze?operation=emotion` |

Speech-to-text and Emotion are two **operations** without their own screen; they deep-link
to the `operation` field of the analysis form. That is why their `active_page` values are
`stt` and `emotion`: they point at the requested operation, not at the screen hosting the
form. An unrecognized `?operation=` value is not rejected; it is ignored and the form stays
on its first option. The source-picker form carries the `operation` field as a hidden input,
so the deep link survives a source switch.

The shell is a two-column CSS grid: a `14.5rem` panel and the remaining content. Below
`900px` it collapses to one column and the panel becomes a horizontally scrollable strip;
there is no horizontal page overflow. The panel is `sticky`, so scrolling the header does
not lose its position, and the row height is 44px. Pico's general `nav` rules center the
list items and push the links outside the list with negative margin; `app.css` resets those
inside the panel, so every row starts from the same left edge and the icons and labels stay
aligned like a single column.

### Primary operator flow

- `/` and `/ui` redirect (307) to `/ui/workspace`.
- `/ui/workspace`: the new server-rendered workspace that shows the source → enroll →
  analyze order. The header shows the first prepared source count (`Sources: n/m ready`)
  next to the primary action and the catalog coverage (`Catalog: covered/total speakers`);
  when coverage cannot be leased it falls back to `Catalog: unavailable`. When a
  configuration warning exists (`source_warning`) it is shown as a page-level alert below the
  workflow. The card on the grid links to the most recently completed job that carries a
  result in the durable store, so the operator can continue where they left off without
  opening Jobs. When there is no completed result, the card shows the empty state that
  redirects to Jobs. The old "First check" card was removed: its ✓/→ marks reflected no
  real state; setup status now travels with the live readiness counts and the workflow
  steps.
- `/ui/sources`: adding, editing, refreshing, enabling, removing and previewing the
  inventory of folder/SQLite sources from the allowed data roots. Forms can be POSTed
  without JavaScript; when HTMX is active the list partial is refreshed. The allowed-root
  explorer lists **both directories and files**; no entry is filtered (hidden files and
  symlinks included, every extension is visible), directories come first. The explorer has
  parent-directory arrows and a way back to the root list plus an editable path field;
  typing the field and pressing **Go** loads the new location. Folder and database picks
  can carry the path into the form with JavaScript; without JavaScript the path field is
  edited directly. A registered source row has an **Edit** form that changes name, path,
  type, folder layout and speaker pattern, a **Refresh** button that rescans the inventory,
  and the existing enable/disable/remove actions (validated identically to
  `DataSourceRegistry.update`). HTMX validation errors are also shown inside the list
  partial; without JavaScript the full-page form response applies. The explorers use the
  same safe-root validation; the source security check reuses the existing
  `api.allowed_data_roots` and `/v1/data-sources` logic.
- `/ui/enroll?source=<id>`: enrolls all, the first N or the selected speakers from the
  source inventory in the background; GSM sources support the role/channel and split
  enrollment modes. For managed **folder** sources the page additionally offers a per-source
  **record-filter quick set** (minimum duration, minimum file size, maximum duration, the
  over-duration policy and the head/tail crop window). Empty fields follow the global
  `audio` configuration; the saved values are stored on the source record and applied to the
  enrollment runs started from that source (the standard `enrollment.effective_audio_config`
  folds — the strict-filter base and the forced tail window — still apply on top). The card
  shows a **live preview** of what the form values will do for that run; the preview comes
  from the `POST /ui/partials/enroll/filter-preview` partial and reuses the effect rows of
  the record-thresholds card. The preview is a separate `hx-post` placed **inside** the
  quick-set form, so it carries `hx-target="this"`: HTMX forwards `hx-target` to the
  innermost element, and because the form targets its whole region (so the card returns
  after save), the preview response replacing the region's `innerHTML` would erase the
  card, its fields and the save button moments after page load.
  Save/reset goes to the `POST /ui/enroll/filters` endpoint: when HTMX is active the
  filter region is **replaced in place** with the outcome notice (no page reload; the
  region is redrawn with the real values from the record), otherwise the classic PRG
  redirect applies. Because the quick set lives on the source record, the
  `/v1/data-sources/{id}/enroll` JSON run inherits it too.
  The enrollment run also does not redirect to `/ui/jobs`: with HTMX the form posts into
  the `#enroll-job-region`, the region replaces itself (`hx-swap="outerHTML"`) and the page
  does not reload; the selected scope and filters stay in the form. The job card finishes
  its own flow inside the region, so you can read what the run did and immediately start
  the next run from the same source. Rejected submissions replace the same region with
  422/409. Without JavaScript the classic PRG applies: a 303 redirects back to this page
  with `?source=<id>&job=<id>&notice=queued`; the `job` query shows the job card on this
  page too. Because the record-filter quick set decides which records the run picks up, it
  comes before the enrollment form; it stays where it is read before moving to the start
  button. Every identity in the speaker list links to the `/ui/speakers/{id}` detail page;
  the link sits **outside** the `<label>`, because a link embedded in a `<label>` would
  also trigger the control it wraps, and reading the record would enroll the speaker in the
  next run.
- `/ui/analyze?source=<id>`: starts one `identify`, `verify`, `process`, `emotion` or
  `transcribe` run by picking a relative audio file inside the source. The operation picker
  is not a `<select>` but **radio cards** carrying the operation name and a one-line
  description each (native `fieldset`/`radio`; the selected card is highlighted with
  sibling selectors, the radio input stays in the accessibility tree). Because an operation
  is usually an ordered step over the same record, the run does not redirect to `/ui/jobs`:
  with HTMX the form posts into the `#analysis-job-region`, the region replaces itself
  (`hx-swap="outerHTML"`) and the page does not reload; the selected file, operation,
  metric and speaker id stay in the form, so they are not re-picked for the next run. The
  job card completes its own flow (`data-job-stream`, the terminal partial
  `/ui/partials/jobs/{id}`) inside the region. Rejected submissions also replace the same
  region with 422/409, so the error is read next to the form and the form is not lost.
  Without JavaScript the classic PRG applies: a 303 back to this page with
  `?job=<id>&notice=queued`; the `job` query shows the job card on this page too, keeping
  the `operation` selection.
  **Fields are only offered where the operation reads them.** Which optional input is read
  by which operation is defined in one place, in the `ANALYSIS_OPERATION_FIELDS` dictionary
  of `sa_app.api.analysis`: `metric` is read only by `verify` and `process`, `speaker_id`
  only by `verify`. `identify` evaluates all four metrics unconditionally
  (`identify_metrics`), and `emotion` and `transcribe` never read the metric because they
  do no embedding comparison; the metric control is hidden in those three operations,
  because a control that does not change the run would be misleading. `speaker_id` is not
  free text but a **`<select>` of the catalog speakers that have a profile for the active
  model**; because validation calls `get_profile(speaker_id, model_key)`, only these
  values can work. If the catalog changed while the page was open (a speaker merged or
  deleted), the submission is rejected with 422 as a form error.
  Hidden controls keep sitting in the DOM and being hidden does not stop them from posting,
  so the director drops the fields it did not read (`operation_reads_field`); otherwise
  `metric=hamming` would be written to the job record as an unseen value. Field visibility
  mirrors the `scope-field` pattern of the enrollment form: on engines that support
  `:has()` only the relevant field is shown per the `data-op` list, on the rest every
  control stays visible and the form keeps working.
  Because the file picker is a **non-searchable** `<select>` it partially lists a large
  source: `source_audio_choices` limits the options to `AUDIO_CHOICE_LIMIT` (1000) and
  returns the source's total file count alongside. When the list shrinks, the page says
  "Showing the first N files; the source has M audio files"; a silently shortened list
  would look like there are no other records in the source.
- `/ui/source-analysis?source=<id>`: measures the **duration and size distribution** of the
  records in a folder source (header reads only, no decode). Duration and size are now
  presented in a **single histogram card**; the card's button toggles the chart between the
  two metrics and the two data series travel in one server-side payload. For each metric
  there are statistics (shortest, median, mean, p90, longest), a lazily loaded Chart.js bar
  chart and a table fallback that is readable without JavaScript (when the enhancement
  fails, both tables stay visible). The distribution card sits **above** the
  sub-directory navigation card: record statistics are read first, folder scanning is
  secondary.
  When `&path=<sub-folder>` is given, scanning is scoped to that sub-folder only: the page
  shows a **breadcrumb path** down to the current folder and a clickable **sub-directory
  list** (each with its file count); clicking a directory rescans only that subtree, and
  escape attempts containing `..` are rejected. The list is a narrow, **multi-column**
  (compact 2-4 column tile) grid; when it grows long enough to span several pages (36 per
  page) it carries a pagination bar with `&page=` links; the per-page/total count keeps the
  current `source` and `path` scope, a folder or breadcrumb link resets the page, and
  invalid page requests are clamped to the nearest real page. Folder, breadcrumb and
  pagination links replace only the region **below the source picker** while HTMX is active
  (the address bar moves with `hx-push-url`); without JavaScript the same links are normal
  full-page navigation. The **Record
  thresholds** card compares the distribution against the effective enrollment
  configuration (`enrollment.effective_audio_config`: minimum duration/size, the
  max-duration policy, the tail/head crop window): how many records are skipped, rejected
  or truncated, and what share of the records is shorter than the crop window. While the
  crop window is active the max-duration policy is not applied (`AudioPreprocessor`
  prioritizes the window); the endpoint then returns `null` in the `overMaxDuration` field
  and the card shows that as "not applicable". When most records (≥50%) sit below a
  threshold, a page-level warning is shown; this can indicate, for example, that enforcing a
  120-second strict filter on a source where most records are under a minute would be the
  wrong choice. The same data is also available as JSON from
  `GET /v1/data-sources/{id}/analysis`.
- `/ui/jobs`: persistent job history, terminal results, progress controls and CSV export.
  Running cards receive a **notification** over the SSE stream (`/ui/jobs/{jobId}/events`):
  when the job reaches a terminal state the card is again rendered by the server from the
  same HTMX partial endpoint (the partial is not re-executed inside JavaScript). When the
  stream cannot start or drops, the card automatically falls back to 1-second HTMX
  polling, so progress does not freeze without a push channel. With JavaScript off the card
  has a **Refresh status** link, so JavaScript is not required for progress. On the card of
  a job in a terminal state, a **result summary** sits right below the progress bar: the
  number of candidate audio records processed by the enrollment run, the new speakers, the
  speakers added to the existing catalog and the skipped speakers; for single-file
  `process`/`identify` runs, the speakers found and their known/unknown distribution
  against the catalog. So the result does not stay only in the collapsible raw JSON. The
  summary is derived from the `BatchEnrollmentResult` totals (`totalFiles`, `newCount`,
  `existingCount`) or the `ProcessingResult.speakers[]` identities; for result shapes that
  have nothing to count (`verify`, `emotion`, `transcribe`) it is not shown at all.

- **Theme switch:** a 44 px button in the header reports the dark theme state with
  `aria-pressed`; its label names the button's next action ("Switch to dark theme" /
  "Switch to light theme"). The choice is stored in `localStorage` under
  `sesatlas-theme` and written to `<html>` as `data-theme`. Until a choice is made the page
  follows the operating system's `prefers-color-scheme` and updates the theme if that
  preference changes at run time. **The dark palette works on both triggers:** the OS
  preference (also valid without JavaScript) and the explicit choice; the palette colors
  live in one place in the `--dark-*` custom properties, and an explicit "light" choice
  always beats the operating system. The heavy-work slot is **single** and a second job is
  not queued; it is rejected with a clear 409 and the interface shows a Turkish message
  naming who fills the slot and with which file (e.g. "Tek ağır iş slotu şu anda dolu:
  analiz · alice/two.wav çalışıyor…") instead of the English `JobBusyError` text, and the
  job strip carries a "single slot" note. Queueing, a waitlist or a "you are #2" mechanism
  is deliberately absent.
  The terminal result card reads the result payload the server embeds and draws four views:
  **waveform** (wavesurfer, optional), **speaker timeline**, **match-score chart**
  (Chart.js, optional) and **result tables**. The result blocks line up in two columns on
  wide screens: the result column on the left (identity badge, score chart, match table,
  emotion section) and a height-capped **transcript** column on the right; on narrow
  screens or when one side is missing it falls back to one column (`auto-fit` grid, which
  leaves no stray empty column). The DOM order is result-before-text, so keyboard focus and
  reading order match the visual order. The
  speaker timeline draws the `speakers[].segments[]` (or `segments[]` for the `diarize`
  operation) items as percentage-positioned strips over the audio duration, each carrying a
  text label and a time range; internal labels like `SPEAKER_00` are read as "Speaker 1",
  and the name is shown when one exists. Because the timeline relies only on the server
  payload and the local `<audio>` duration it stays visible even when the waveform library
  fails to load (obeying_UI rule 3).
  Match results are normalized into a single row list for every operation
  (`speaker_results` filter): metric-ful `identify` returns `results[]`, `process`
  `speakers[]`, the bare candidate result the `candidates[]` envelope, and `verify` returns
  the listless flat `{speakerId, decision, similarity, threshold}` envelope folded onto one
  row. So both the **identity badge** and the match table are not limited to `process`;
  previously only the raw JSON showed an `identify` result in the interface and the `verify`
  decision only stayed inside the collapsible raw JSON detail. The badge's arc is clamped
  from the -1..1 similarity scale to 0–100 via `similarity_pct` and is drawn **entirely on
  the server**: the arc is decorative (`aria-hidden`), the real accessible content is the
  identity, the raw score and the decision text; so neither a library nor JavaScript is
  required.
  The result of the `transcribe` operation is also listed as a **transcript** block: the
  `transcript.segments[]` records are grouped into utterances by a 0.6-second gap threshold
  (Jinja filter `utterances`, time format `timestamp`) and every row becomes a real
  `<button>` that seeks the player to the related second; when the waveform is present it
  advances with the `timeupdate` bridge. Because `TranscriptSegment` carries only start,
  end, text and confidence, a two-column "customer/agent" chat layout cannot be derived
  from this payload; that is a data gap, not a screen gap.
  Emotion results (the `emotion` operation or its embedded form in `process`) are shown in
  the **Emotion analysis** section: a dominant emotion and sentiment badge in the header,
  and a timestamped window list below. The **emotion strip** aligned to the recording
  duration (window colors: green positive, red negative, gray neutral) is not inside the
  section but sits in the media block right below the speaker timeline: the two strips
  share the same time scale, so who spoke when and how they felt is visible at a glance.
  Windows with no speech have no summary and are not listed. The strip also relies only on
  the server payload and the local audio duration, so it needs no optional library.
- `/ui/catalog`: speaker catalog, search/filtering, reference operations and the
  integrity/coherence summary.
  **Filters search as you type.** The toolbar is still a plain GET form, so without
  JavaScript "Filter" (or Enter) returns the same filtered page; when HTMX is active, the
  same fields replace the `#catalog-speakers-region`. Typing is debounced with
  `input delay:300ms`, Enter and "Show inactive records" fire immediately; without the
  debounce every keypress would be a server query. The HTMX request carries `speakersOnly=1`
  and returns **only the speaker table**: the integrity card and the duplicate check are not
  re-drawn per keypress, and the check itself (comparing every speaker against the whole
  catalog) is the real cost freezing the screen. Without this flag the endpoint returns the
  whole page and a second page slot would land inside the region. The region is the
  `partials/catalog_speakers.html` partial; `catalog.html` pulls it in with `{% include %}`,
  so the markup from the search result is the same as from the page. The header reports the
  total too when a filter is active (`1 / 60 speakers`) — counting only the matching rows
  would make the catalog look as large as itself. A search with no match gives a response
  separate from an empty catalog (`cat.nomatch.*`). The "Select all" / "Deselect all"
  buttons of the bulk toolbar check/clear all the row checkboxes (re-bound as the live search
  region changes) and operate only on the rows the filter left, so it is possible to narrow
  first and then bulk-delete/restore within that set. The enrolment screen's "Pick from
  list" picker uses the same button pair.
- `/ui/speakers/{id}`: **one speaker's enrollment provenance**. The catalog answers "which
  references does it have"; this page gives the rest: identity, per-model profile status,
  **the recordings used** (file name *and* path relative to the source root, channel,
  duration, activity, clipping, quality, added-at, active/unselected), **enrollment
  settings** (that speaker's latest reference's own `extraction_config` values next to the
  current configuration, with differences flagged), **enrollment runs** and **skipped
  recordings** (with the reason the run gave; they survive after the job record is gone).
  An unknown id returns 404; an inactive speaker is drawn with a warning. The stored path
  is a snapshot: when the file moved or the source was removed, the page shows plain text
  instead of a link, and a reference that did not come from a registered source says
  "not from a registered source". The side panel marks the `catalog` entry (the operator
  arrives from there). The page is opened from the inline reference card of the catalog,
  the speaker list of the enroll screen and the result of a finished enrollment job.
- `/ui/catalog?duplicates=1`: the **duplicate speaker check** of the catalog. Because the
  check compares every speaker signature against the catalog (each person is `dedup_top_k`
  candidate queries) it does not run on the default page draw; the operator triggers it on
  demand with the "Check duplicates" button. The result comes in a single tight table
  regardless of threshold: every similarity pair is one row with the score and both sides'
  speaker id, name and reference count. The threshold only separates the "kind" badge
  (`auto-mergeable` / `suggestion`).
  - **Decide by listening**: both sides of every row play **the reference audio stored at
    enrollment** for that speaker (`/ui/catalog/speakers/{id}/reference-audio/{file}`), so
    the operator confirms the match by ear. When a speaker has several stored recordings an
    inline dropdown sits next to it. The audio is saved when `enrollment.store_reference_audio`
    is on; when it is off or the file is missing, the row offers no player and says
    "no audio recorded". Because a speaker swallowed by a merge has its row deleted, its
    stored audio is no longer served either.
  - **Similarity filter**: the "Minimum similarity" field genuinely hides the rows with the
    `minScore` GET parameter — it does not just clear the checkboxes. The **Auto** value is
    `duplicate_score_threshold` (0.95), i.e. the threshold the deduper itself calls
    "mergeable": the default view shows only the pairs above it, weak suggestions can be
    inspected with one click but do not arrive pre-checked for an irreversible bulk merge.
    The value is clamped to the 0–1 range; a non-numeric `minScore` silently falls back to
    the auto value. The filter is a GET form, never submits a merge, and sits outside the
    merge form (HTML does not allow nested forms).
  - **Bulk selection**: every row has a checkbox, and "Merge selected" merges the checked
    pairs in one step. "Select all" / "Deselect all" operate only on the rows the filter
    left, so narrowing first and then bulk-selecting within that set works; the selection
    counter updates live. Connected rows (like A~B and B~C) are collected into one group,
    because a merge is destructive: when a speaker is swallowed it is deleted, so a second
    merge would hit a deleted identity. In each group the speaker with the most references
    is kept (ties by alphabetical order) — the same as the deduper's canonical rule. There
    is also "Merge all candidates" which merges every group with one button.

  When the filter leaves no pair above the threshold the card says "no pair above this
  similarity value" and offers a way back to the auto value — it does not declare the
  catalog clean.

  After a merge, the references are carried, the byte-identical audio is dropped, the
  centroids and the active reference set are recomputed, and the search index is rebuilt
  once. When the check is disabled in the configuration, the card says so and does not
  offer the merge buttons.
  **Every destructive catalog operation asks for confirmation.** Merge, speaker delete and
  reference delete are irreversible, so they carry a separate confirmation step via
  `hx-confirm` (reference audio moves, separate speakers leave the catalog); source removal
  (`hx-confirm` with `src.remove_confirm`) already did. The bulk catalog bar splits the
  delete and restore buttons into separate buttons: only the delete asks for confirmation,
  restore stays one click.
- `/ui/admin/settings`, `/ui/admin/settings/advanced`, `/ui/admin/benchmarks` and
  `/ui/admin/system`: management areas separated from the operator flow. Settings apply at
  run time; the benchmark screen lists history per run with the model, the file count and
  the score columns, and manages deletion and restore (a run-start control contract is
  deferred separately); each run opens a `/ui/admin/benchmarks/{id}` detail page: scores,
  run settings (key values + the full configuration), data coverage, per-speaker results,
  confusions, unreadable files and the raw report. The system screen shows the database,
  model, search and optional service state.
- The settings area has two sub-tabs. **Service settings** (`/ui/admin/settings`) edit the
  nine frequently used keys; **advanced settings** (`/ui/admin/settings/advanced`) edit the
  whole schema. The sub-tabs are plain links, no JavaScript required.
- **Recording duration is visible in every record list.** The duration comes from two
  separate sources and the interface does not distinguish which one applies:
  - **Read from disk (records with an audio file)**: the file picker of the analyze screen,
    the speaker list of the enroll screen, the per-source inventory partial and the
    sub-directory list of the source analysis. `soundfile.info` reads only the **header**,
    it does not decode audio; the value is updated on every request and is not stored.
    `DurationProbe` caches per request, so a page walking the same tree twice (source
    analysis scan and sub-directory list) does a single header read per file. This filter
    is optional: callers that do not want the duration (path resolution, bulk work) do not
    read a header per file.
  - **Read from the database (speakers stored at enrollment)**: the duration column of the
    catalog speaker table is the `speaker_references.speech_duration_seconds` sum. Because
    the audio itself stored at enrollment is not kept (see `store_reference_audio`), this
    is the only length the catalog can report; it is the sum across every model.

  An unreadable file is shown as **"—", not as zero seconds**: a record whose header
  cannot be resolved is not a record of zero length. In totals, the unreadable file count
  is kept separately so an incomplete total is not reported as complete.
- The application does not reload the page: when HTMX is active the related form region is
  **replaced in place** with the outcome notice and the effective values; because the
  schema can change these paths, the advanced region also includes the path-summary card. A
  rejected submission reflects the written values back, a successful one shows the real
  values from the configuration. Without JavaScript both screens keep working with PRG
  redirects.

### Interface language

- `/ui/lang/{tr|en}?next=<path>`: sets the `sesatlas-lang` cookie for one year
  (`SameSite=Lax`) and redirects (303) to `next`. It works from the two links in the
  header; no JavaScript required. `next` is accepted only as a same-origin absolute path;
  external targets and targets starting with `//` are ignored and `/ui/workspace` is used.
  The link carries the current page address percent-encoded; left raw, the parameters
  after the first `&` would count towards the link's own query and be lost from the path,
  so a filtered page like `?operation=verify&source=…` reopens in the same state after a
  language switch.
- Without a cookie, the first supported tag of the `Accept-Language` header is used; when
  that is absent, Turkish is used.
- The theme choice is applied **before the first paint**. Because `app.js` loads with
  `defer`, it runs after parsing; until then there is no `data-theme` on `<html>` and the
  dark palette kicks in with `@media (prefers-color-scheme: dark)`. So when the operating
  system was dark and the stored choice was light, every page refresh first painted dark
  and only then went back to light. A short, non-deferred script in `base.html`, placed
  after the styles, reads the single key from `localStorage` and sets `data-theme`; the
  key is the same one as `THEME_KEY` in `app.js` and the two must change together. In a
  browser with storage access disabled, the attribute is never set and the media query
  keeps working as before.
- Only the presentation layer is translated: navigation, headings, form labels, buttons,
  table headers, status/empty-state texts, error and success notices, plus `aria-label`,
  `title` and `alt` texts. API paths, domain names, configuration keys and values, job
  `kind`/`state` values, speaker kinds (`HUMAN`, `ROBOT`) and CSV headers stay English;
  the scripts and API clients reading them must not break. Data the operator enters (source
  names, paths, speaker display names) is not translated.
- The catalog is the `CATALOG` dictionary in `src/sa_app/ui/i18n.py`. Turkish is the source
  language: resolution returns `tr` first, then the key; a missing entry is read as plain
  Turkish text instead of the raw key. Templates call `t('key')`, the director uses
  `translate(key, locale)` for the notices and errors it creates itself. `app.js` receives
  the resolved catalog via `<script type="application/json" id="ui-strings">`.
- For the detailed contract and the rationale see `docs/interface/ui-standard.md` §4a.

The selected source is carried in the URL, so the enroll/analyze context survives a page
reload or a share on a tablet. The UI and the JSON API share the same source inventory,
allowed root, relative path and the common enrollment/analysis helpers; so when a source
record or file changes, re-resolution and the security check run at run time. UI job
results are written to the `JobStore` snapshot as JSON-safe; raw audio, embedding or an
absolute source path is never added to the snapshot. Completed, failed and cancelled jobs
are kept in a persistent terminal state.

### Transition compatibility

Old addresses redirect (307) to the new path-based pages:

- `/ui/tools` → `/ui/analyze`
- `/ui/data` → `/ui/sources`
- `/ui/speakers` → `/ui/catalog`
- `/ui/library?tab=register` → `/ui/enroll`
- `/ui/library?tab=catalog` → `/ui/catalog`
- `/ui/library?tab=coherence` → `/ui/catalog#integrity`
- `/ui/workspace?tab=...` → the related new address

The `source` query parameter is preserved onto the matching new addresses. `/ui/settings`,
`/ui/architecture`, `/ui/dashboard` and `/ui/benchmark-details` redirect (307) to
`/ui/admin/settings`, `/ui/admin/system`, `/ui/workspace` and `/ui/admin/benchmarks`, not to
the old presentation modules. Old CSS/JS addresses also redirect to the packaged
`/ui/assets/app.css` and `/ui/assets/app.js` addresses.

### Accessibility and responsive behaviour

The new shell uses semantic `nav`, `main`, `footer` and `aria-live` regions; the brand, the
language switch and the theme button sit in the left panel instead of a top bar. The left
panel lists every screen with its own entry; the verification-history
(`/ui/admin/benchmarks`) screen has its own entry and marks it with `aria-current="page"`.
Every form field has a label, error messages are served with `role=alert`, status messages
with `role=status`. Focus is visible, touch targets are at least 44px, and at mobile width
the single-column layout applies instead of horizontal page overflow. When HTMX fails,
standard form submission and full-page navigation work.
Browser session-cookie web authentication has not been added at this stage; the existing
bearer-token contract is kept for the JSON API.

Primary navigation is the `nav.side-nav` landmark, and the active entry is marked with
`aria-current="page"`. This mark is searched only inside the panel's own `<nav>`: the
sub-tabs of the management screens also use `aria-current`, which is a separate navigation
level.

### Style and packaging

The new pages use neither inline `<style>` nor Python-generated HTML. The common shell, the
responsive layout and the state styles live in `src/sa_app/ui/static/app.css`; the small
progressive-enhancement behaviour is in `app.js`. Templates are packaged under
`src/sa_app/ui/templates/`, and the FastAPI application serves the `/ui/assets` path
statically. CDN libraries are used only in the presentation layer; no domain computation or
file access is handed to the browser.

## Core endpoints

| Method/path | Purpose |
|---|---|
| `GET /health` | Is the process alive? It does not have to load the model. |
| `GET /ready` | Is the selected model, the DB, and the VAD/diarization files available? |
| `GET /v1/version` | Application, algorithm contract and active backend version/inventory; per-component resolved device (cpu/cuda) in the `devices` field. The `resources` field reports the detected `cpuBudget`, `memoryBudgetMb` and `threadBudget`. |
| `GET /v1/speakers` | Lists the active speakers; `includeInactive=true` also returns the deleted ones. Every row carries a per-person `{modelKey, dimension, profileCount, referenceCount}` breakdown in the `models` field. When the embedding extraction configuration of the active references drifts from the current settings, the row returns `configMismatch=true`. |
| `GET /v1/speakers/config-status` | Returns the current critical embedding parameters (`currentConfig`), the fingerprint, and the number/list of speakers drifting from the active settings. |
| `GET /v1/speakers/{id}` | One speaker: identity, per-model profiles, references and `settings` (`stored`, `current`, `currentFingerprint`, `mismatch` and a key-by-key `diff`). Reads only the database; `includeInactive=true` also returns the inactive speaker, otherwise 404. |
| `GET /v1/speakers/{id}/runs` | The enrollment runs that touched the speaker (fresh additions), each with its resolved `settings` and the speaker's outcome in that run; plus `warnings` — the records the run skipped and why. They survive after the job record is gone. |
| `GET /v1/coherence` | The common catalog health report — the "Integrity" tabs of the library management screen and simple queries consume the same data together. Accepts `checks=config,duplicates,thinSpeakers,coverage` (comma-separated subset, all by default) and `minActiveReferences` (default 2). `config` returns speakers with a mismatched fingerprint, `duplicates` the overlapping clusters/suggestions, `thinSpeakers` the people below the minimum reference count, `coverage` the speaker count per model and the missing model keys. The flat `issues` list carries `{kind, severity, speakerIds, detail, action}` for every finding; an unknown `checks` value returns 422. |
| `GET /v1/embedding-models` | Label/approach metadata of the known embedding models (a description of the signature extraction method). |
| `PATCH /v1/speakers/{id}` | Updates the display name (`displayName`); a metadata change, no index rebuild needed. |
| `POST /v1/speakers/{id}/tag` | Tags the speaker kind as `HUMAN`/`ROBOT`; the reserved `ROBOT` profile cannot be turned back into `HUMAN` (see [../engines/enrollment-and-persistence.md](../engines/enrollment-and-persistence.md)). |
| `POST /v1/speakers/{id}/restore` | Restores a soft-deleted person and refreshes the index. |
| `GET /v1/speakers/{id}/references` | Lists all of the person's references (active/inactive) in the active model. |
| `DELETE /v1/speakers/{id}/references/{ref}` | Deletes a single reference; the active set and the centroid are recomputed, the index refreshed. The last reference cannot be deleted. |
| `POST /v1/enrollment` | Creating/replacing a profile from multiple references. When `mode=newPerson` is given the provided name becomes the display name and a unique id (`slug-xxxx`) is generated automatically; the default `existing` appends to the existing id. |
| `POST /v1/enrollment/batch` | Creating/replacing multiple profiles from a folder layout or a CSV mapping. |
| `POST /v1/enrollment/recording` | Diarizes a single recording and enrolls every speaker as a separate persona (multipart: `audio_file`; optional `recording_id`, `display_name`). While `enrollment.register_recordings_split` is on, `544111_s1`, `544111_s2`, … ids are produced; when only one speaker comes out, the plain id is used. A re-run **appends** to the same ids; an id colliding with another recording falls to a unique `-xxxx` suffix. CLI counterpart: `register-recording`. |
| `DELETE /v1/speakers/{id}` | Soft-delete and index rebuild. |
| `POST /v1/speakers/bulk` | `{action: "delete"\|"restore", speakerIds: [...]}` — bulk soft-delete/restore in one call, one index rebuild; 404 for missing ids. |
| `POST /v1/speakers/merge` | `{sourceId, targetId}` — carries every reference of the source person to the target (dropping byte-identical audio evidence), recomputes the target's affected model centroids, removes the source id from the catalog. |
| `GET /v1/speakers/duplicates` | Re-compares the active people in the catalog (the current search backend + `score_speaker`; each person is `speaker_management.dedup_top_k` candidate queries). Pairs above `duplicate_score_threshold` come back in the linked components as `autoMergeCandidates`, those between the threshold and `suggestion_score_threshold` as `suggestions`; `metric` (`search.metric` when `auto`), the thresholds and `catalogSize` are added to the response. When `speaker_management.dedup_enabled` or `search.enabled` is off: `enabled: false`. |
| `POST /v1/speakers/duplicates/auto-merge` | Re-runs the scan and merges every auto-merge group into its canonical (most-referenced) id; optional `{canonicalIds: [...]}` processes only the selected groups. References are carried (byte-identical audio dropped), centroids recomputed and the index rebuilt once; per group `{canonicalId, mergedIds, movedReferenceCount, droppedDuplicateCount}` is returned. When there is no group: `status: "NO_DUPLICATES"`. |
| `POST /v1/embed` | Single-audio embedding metadata; the raw vector is off by default. |
| `POST /v1/identify` | Single-speaker-stream search; `all_metrics=true` returns all four metrics together. |
| `POST /v1/verify` | ACCEPT/REJECT against the claimed single profile. |
| `POST /v1/diarize` | Temporary speaker time segments. |
| `POST /v1/process` | All speaker results and timing after channel/diarization. |
| `POST /v1/process/enroll` | Enrolls one detected single speaker of a multi-speaker analysis into the catalog (JSON: `source`, `speakerLabel`, `mode`, `displayName?`, `speakerId?`). `source` resolution: `{token}` for a single upload (playback/retention token), `{token, path}` for a bulk row of a folder upload (relative path inside the token root, escaping yields 422), `{path}` for an absolute path inside the library store or a registered folder source. The analysis reruns deterministically from the token; `mode=newPerson` produces a unique `slug-xxxx` id, `mode=existing` **appends** the detected speaker's segments to the existing person (merge — nothing is deleted). Enrollment quality checks (`enrollment.min_total_speech_seconds` range) apply, the enrollment-level strict filter/window rules do not (the input is acknowledged speech slices). Unknown `speakerLabel` → 422, expired token → 410, unrecognized path → 422. |
| `POST /v1/emotion` | Acoustic emotion timeline and summary scores per channel/diarization. |
| `POST /v1/transcribe` | Turkish transcript with the selected local STT model and persistent run artifacts. |
| `POST /v1/analysis/batch` | Multi-file bulk analysis — one call, every source type. The **multipart** body (folder upload) takes `operation`, `relative_paths` + `audio_files`; optional `speaker_id`, `metric`, `all_metrics`. The **JSON** body (`Content-Type: application/json`) resolves registered sources: `{"operation", "paths", "source": {"type": "data-source", "id"} or {"type": "library"}, "speakerId", "metric", "allMetrics"}`. It supports the same five operations (`identify \| verify \| process \| emotion \| transcribe`); the results come back per file as `COMPLETED`/`ERROR` rows inside `{total, completed, failed, results}`, using the single heavy-work slot with a `phase=upload → analyze` progress. Every row carries the file's path from the source root in the `sourcePath` field (the visible `file` field is the single file name). For a multipart `process` run the response adds a short-lived server-held upload-tree token, `retentionToken`, for the detected speaker records; `POST /v1/process/enroll` resolves the source row with this token + `sourcePath`. |
| `WS /v1/stream` | Processes the 8 kHz PCM16LE stereo telephone stream as one speaker per channel. |
| `WS /v1/stream?emotion=true` | Opt-in addition of periodic 10/5-second emotion events to the existing stream. |
| `GET /v1/benchmarks` | Lists recent benchmark runs for the dashboard. |

A benchmark run, bulk enrollment from a source and `/v1/enrollment/batch` upload are
synchronous; during execution the client can poll the `GET /v1/jobs/active` endpoint for the
percentage bar, the processed file/person count, the elapsed time and the age of the last
progress. Only one heavy job runs at a time; a request started while busy returns
`409 JOB_BUSY`. The interfaces do this polling automatically and mark jobs with no progress
for more than 4 seconds with a "last progress X s ago" note.

Bulk enrollment jobs (`/v1/enrollment/batch`, `/v1/data-sources/{id}/enroll`,
`/v1/enrollment/gsm-enroll`) checkpoint between items: a job paused with
`POST /v1/jobs/pause` waits at the next item, continues with `resume` and closes with
`409 JOB_CANCELLED` at the next item via `stop`; the items completed until then stay
enrolled in the catalog, the rest are not processed. `/v1/enrollment/batch` proceeds in two
phases: first `phase=upload` for the file upload, then `phase=enroll` for the speakers; bulk
analysis jobs (`/v1/analysis/batch` multipart or JSON, `/v1/data-sources/{id}/process-batch`,
`/v1/library/process` — the last two are thin aliases using the same validation/resolution
helpers as `/v1/analysis/batch`) also checkpoint, uploading `/v1/analysis/batch` goes
through the `phase=upload → analyze` phases, and per-file failures do not stop the whole job
(a per-file `ERROR` row).
Benchmark runs (normal and prepared verification) checkpoint in their progress callback and
are therefore controllable; single-file analysis jobs (`/v1/data-sources/{id}/process` and
the `/v1/embed`, `/v1/verify`, `/v1/identify` … endpoints using `run_inference`) can be
paused/stopped at the checkpoint before the job starts — the inference that has started is
not cut until it completes. So every heavy job exposes Pause/Stop control; no job starts
with `controllable=false`. During a pause the job record stays busy; new heavy jobs get
`409 JOB_BUSY`.
The `state` field of the snapshot becomes `running|paused|cancelled`. When a cancellable
file is known it also carries a `currentAudioUrl` field in the snapshot (bulk/single
analysis jobs from a data source); the job card shows a playback control for that record.
In the stored result of an enrollment job, every `ENROLLED` row carries the names of the
reference recordings saved at enrollment in its `referenceAudio` list; the result table of
the job detail card offers the same playback control per row.

Every page carries a **job strip** in the fixed header: `GET /v1/jobs/active` is polled and
the phase label (Uploading files / Enrolling speaker / Analyzing audio files), the
percentage, the elapsed time and the current file are shown. The full controls
(Pause/Resume/Stop buttons inside `/ui/jobs`) live in the detailed job card; both views use
the same `POST /v1/jobs/pause|resume|stop` endpoints.

The polling cadence adapts to the job: `1 s` while a job runs, `5 s` while none runs (not a
request every second while idle; when a job starts it quickens on the next turn), and an
immediate turn when the tab becomes visible again. While a job runs, a linear remaining-time
estimate (`~2 min 20 s left`) from the finished work and the elapsed time is shown; the
estimate is not shown until at least one unit is done and until the job finishes, and the
time is frozen for paused jobs.

The analysis endpoints (`/v1/identify`, `/v1/verify`, `/v1/process`, `/v1/diarize`,
`/v1/emotion`, `/v1/transcribe`, `/v1/embed`, the data-source `/process`) run heavy local
model code in a **separate child process** by default (`api.inference_executor=subprocess`):
a segfault or CUDA abort cannot kill the API worker. When the child does not finish within
`api.inference_timeout_seconds` (default 600 s) it returns `504 INFERENCE_TIMEOUT`, when it
dies with a signal/bad exit `503 INFERENCE_CRASH`; responses are correlated with
`X-Request-ID`. Environments that cannot spawn a child process (and the deterministic tests)
use the in-process mode with `api.inference_executor=inline` — responses are the same in
both modes. Enrollment and the live `WS /v1/stream` are out of this isolation's scope
(tracked). For the protocol details see
[../architecture/architecture.md](../architecture/architecture.md#inference-isolation-subprocess).

`api.thread_budget` (default `null`) bounds the local thread pools (OpenMP/OpenBLAS/MKL);
while `null` the budget is detected **automatically** from the container's cgroup/CPU
affinity limit, so machine-specific `--workers`/thread arguments are not needed in the run
command. The API process applies the automatic budget before NumPy loads
(`api/__init__.py`); an explicit value is enforced in every analysis child process's
environment. The detection logic lives in `sa_app.resources`. For the detection order see
[../architecture/architecture.md](../architecture/architecture.md#resource-budget-threads).

| `GET /v1/benchmarks/{id}` | Returns the full record of a single run; the detail page uses this. |
| `DELETE /v1/benchmarks/{id}` | Moves the run record into the `trash/` directory under the history folder (it drops out of the lists). |
| `POST /v1/benchmarks/{id}/undelete` | Restores the run record from the trash. |
| `POST /v1/benchmarks/run` | Runs the test with the temporary metric/threshold settings on the selected dataset; for CSV datasets every manifest row runs exactly once (`testRuns`/`warmupRuns` are ignored, warmup is forced to 0). Only the quick check with `datasetPath=__builtin_smoke__` still reads the `warmupRuns`/`testRuns` options (default 0/4). |
| `GET /v1/jobs/active` | Live progress snapshot of the running heavy job (benchmark, batch enrollment, bulk/single analysis); `{"active":false}` while idle. The `state` field is `running\|paused\|cancelled`, the `phase` field states what the counted unit is (`upload` = uploaded file, `enroll` = enrolled speaker, `analyze` = analyzed audio file), and the `controllable` field reports that the job checkpoints (i.e. pause/stop can actually take effect); when the processed record is playable it also carries a `currentAudioUrl` field. |
| `POST /v1/jobs/pause` | Keeps a controllable (`controllable=true`) running job waiting at the next checkpoint; `409` when none is busy, the job is not `running`, or it is not controllable. |
| `POST /v1/jobs/resume` | Continues a controllable (`controllable=true`) paused job; `409` when none is busy, the job is not `paused`, or it is not controllable. |
| `POST /v1/jobs/stop` | Cancels a controllable (`controllable=true`) job at the next checkpoint (closes with `409 JOB_CANCELLED`); `409` when none is busy or it is not controllable. |
| `GET /v1/benchmark-datasets` | Lists the available manifests and the built-in quick check. |
| `GET/POST /v1/data-sources` | Lists the local data-source inventory or adds a source (`speakerIdPattern` optional). The list also contains the virtualized (synthetic) `active-database` (SQLite catalog) and `library-store` (stored reference recordings under `paths.enrollment`; `sourceType=library`, the `enabled` field reflects `store_reference_audio`) entries — the interfaces consume them like the rest of the list. |
| `GET /v1/data-sources/preview-speakers` | Unique speaker and skipped-folder preview for a path+pattern (root-protected). |
| `POST /v1/data-sources/select-path` | Selects a local folder/SQLite path with the system file dialog; requires `api.allow_local_file_dialog=true` (default). |
| `GET /v1/data-sources/browse` | Lists the folders and files under `api.allowed_data_roots`; no entry is filtered (hidden files, symlinks and every extension are visible), directories come first. An extra endpoint for remote or headless clients. |
| `PATCH/DELETE /v1/data-sources/{id}` | Refreshes, enables or removes the source from the inventory. |
| `GET /v1/data-sources/{id}/inventory` | Lists the people, profiles and audio files in the source. |
| `GET /v1/data-sources/{id}/analysis` | Returns the duration/size distribution (histograms, percentiles) of the records in a folder source and the skip/reject/truncate ratios against the effective enrollment thresholds. |
| `POST /v1/data-sources/{id}/enroll` | Enrolls all/first N/selected people of the source into the active catalog. For GSM sources `gsmMode: "split"` enrolls by diarizing instead of channels. |
| `POST /v1/data-sources/{id}/process` | Single-audio processing on a safe relative path inside a folder source. |
| `POST /v1/data-sources/{id}/process-batch` | Bulk analysis on safe relative paths inside a folder source (JSON: `operation`, `paths`; optional `speakerId`, `metric`, `allMetrics`). Because the source id is given in the URL, the body carries no `source`; the contract and the response shape are the same as the `/v1/analysis/batch` JSON body (a thin alias). |
| `GET /v1/library/recordings` | Lists the reference recordings stored in the enrollment store of the active speaker catalog (when `enrollment.store_reference_audio` is on); returns the protected audio files under `sha256(identity)[:24]/model/…` per speaker, `storeReferenceAudio: false` and an empty list when off/empty. |
| `POST /v1/library/process` | Runs a bulk analysis on the stored reference recordings given via `paths` (paths are accepted only under the `paths.enrollment` root); a thin alias that adds `source: {"type": "library"}` to the JSON body, the contract is the same as the `/v1/analysis/batch` JSON body. |
| `GET /v1/data-sources/{id}/files` | Lists the audio files in a folder source grouped by speaker (for the playback picker). |
| `GET /v1/data-sources/{id}/audio?path=…` | Validates a relative path in a folder source and streams the audio with its MIME type; `Range` requests (seeking) are supported. |
| `POST /v1/playback/retain` | Keeps an uploaded single audio under a short-lived token and returns `playbackToken`. |
| `GET /v1/playback/{token}` | Serves the audio content of the retained upload for `api.playback_ttl_seconds` (default 1800 s). |
| `POST /v1/index/rebuild` | Builds the index from the active profiles of the selected model. |

In folder sources the speaker identity is the **first-level folder name** relative to the
root; files can sit freely in intermediate sub-folders (e.g. `<person>/wav/*.wav` in
VoxForge). The speaker count of the statistics card follows the same rule; audio files
standing alone at the root do not count as a person and fall into the `unassigned` group in
the inventory.

For session folders like `<speaker>-<date>-<code>`, an optional **speaker pattern**
(`speakerIdPattern`, regex) can be used on the source record: the pattern is applied to the
first-level folder name, its first capture group becomes the person id, and folders that do
not match are skipped entirely from the inventory, the statistics, enrollment and benchmark
manifest generation.
The pattern can be entered on the Sources tab in the "Speaker pattern" field with a live
preview (the "Preview" button); the ready examples under the form apply with one click:

| Folder layout | Pattern | Behaviour |
|---|---|---|
| `kisi-20240115-ab12` | `^([^-]+)-\d{8}-[^-]+$` | VoxForge: 173 sessions → 60 people |
| `TR-kisi-20240115-ab12` | `^(?:[A-Za-z]{2}-)?([^-]+)-\d{8}-[^-]+$` | Skips the language prefix |
| `kisi_oturum01` | `^([^_]+)_.*$` | Identity before the underscore |
| `001-kisi` | `^\d+-(.+)$` | Drops the numeric prefix |
| One folder per person | *(empty)* | Default behaviour |

The `scripts/generate_speaker_manifest.py` script that does the same work on the command
line produces benchmark/bulk-enrollment-compatible CSV manifests plus a management-only
transcript CSV (`-recordings.csv`, not used by SesAtlas).

### Audio player (listening to a record)

The new pages use the local `<audio controls>` element as the base player. `ui/static/app.js`
optionally loads wavesurfer.js; even when the CDN or the browser feature fails, the native
audio control and the result table keep working. So that uploaded audios can be re-listened
to on the result screen, the single-operation endpoints (`/v1/identify`, `/v1/verify`,
`/v1/process`, `/v1/emotion`, `/v1/transcribe`, `/v1/diarize`) add a `playbackToken` to the
response; the file is served for `api.playback_ttl_seconds` via `/v1/playback/{token}`.

Benchmark reports contain the catalog snapshot at run time (`report.catalog`: model,
registered people, `coverage.expectedCount/enrolledOverlap/missingFromCatalog`) and the
diagnostic fields: `decisionReasons` (decision reasons of the known rows), `perSpeaker`
(per-person query/hit/UNKNOWN/mean score), `thresholdBlocked` (queries that return UNKNOWN
while the right person was the best candidate — an over-high threshold shows up here),
`topConfusions` (expected→returned confusion pairs), `similarityStats` and `failedFiles`.
Manifests generated from a source folder write every row with `is_known=true`; in this flow
`unknownRejectionRate` is not a measurement and appears as N/A in the interface.

The dataset list comes from `data/manifests` and the active folder sources; `*.example.csv`
files and the synthetic quick check do not appear in the list (the `__builtin_smoke__`
endpoint keeps working for test/CLI use). On the dashboard the threshold and the Top1–Top2
margin fields auto-fill from the selected metric's stored profile; when changed, only that
metric's profile is updated.

## Live telephone stream

When the WebSocket opens, the server announces the expected shape in a `ready` message. The
client sends binary parts of full 4-byte stereo frames. `{"type":"process"}` wraps the
buffer into a WAV container, resamples to 16 kHz and processes the two channels
independently; the buffer is cleared after the result. `{"type":"reset"}` clears without
processing, `{"type":"close"}` closes the session. This release accepts the chunks but
model inference runs in batch on the `process` command.

## Settings endpoints

- `GET /v1/config`: the running config.
- `POST /v1/config/validate`: Pydantic validation; does not change the service.
- `POST /v1/config/apply`: builds the new services and swaps them atomically in the
  process.
- `POST /v1/config/save`: applies the setting to the runner and persists it to the
  `.gui-local.json` file; this local file is not committed to Git.

The same three actions sit as three buttons on the advanced settings screen just like in the
JSON API: `POST /ui/admin/settings/advanced` runs `validate` (only validates, does not
touch the running services), `apply` (applies at run time) or `save` (applies and writes to
`.gui-local.json`) per the `<button name="action">` value. The write is done by
`config.loader.save_local_config`; the JSON API and the UI share the same atomic write, so
the two routes cannot produce a different file behaviour. Validation always runs first, and
a rejected form is redrawn with the operator's written values preserved; the error text
names the guilty key (422). The fields derive from the `ApplicationConfig` schema
(`ui/advanced_settings.py`), the labels are the configuration keys themselves; section
headers and buttons are translated.

`app.mode` is **not offered** on this screen, but it stays in the schema. No code path reads
it: the workspace, source, enroll, analyze, jobs and catalog screens are always served
together, so a mode dropdown would be an option that changes nothing. The key is not
removed from the schema because it exists in `config/base.yaml`, `config/demo.yaml` and
saved `.gui-local.json` files, and `StrictModel` rejects unknown keys; because the form
never sees this key, a save keeps its current value.
Only two YAML files are shipped: `config/base.yaml` (full schema) and
`config/application-docker.yaml` (`SPEAKER_DATA_DIR`/`SPEAKER_MODEL_DIR` relocation for
Docker). The old profiles are now defined as CLI `--set key=value` (or `--key.subkey value`
sugar) override sets on top of `config/base.yaml`; the details are in
`docs/architecture/configuration.md` and the `Makefile` targets. `extends: base.yaml` is
still supported for custom files; nested mappings are deep-merged,
list/scalar values are replaced wholesale by the override.

`api.allowed_data_roots` bounds the trusted filesystem roots that can be registered as a
data source; the default is only the `data/` directory. Adding a source, the inventory,
enrollment and benchmark dataset paths cannot escape these roots. `api.allow_local_file_dialog`
is open by default; the "Open folders" link on the Sources screen shows the server-side
folder/SQLite list only under the allowed roots. Close this key when exposing the
application to an untrusted network.
`api.playback_ttl_seconds` (default 1800) decides how long the uploaded audio is retained
so it can be re-listened to on the result screens.
Both settings are editable from the Settings screen and take effect immediately with
"Apply"/"Save"; the whitelist is an operation boundary and its management depends on the
same reliable frontend (reverse proxy/private network) as the other configuration areas.

The main profile uses CAM++ and `embedding.device=auto`. `auto` picks `cuda` when the PyTorch
CUDA of the same Python environment can actually be used, otherwise `cpu`. When the
embedding model is changed from Settings, the FAISS file of the previous model is rebuilt
with the compatible SQLite profiles of the new model. When there is no compatible profile,
the model change still applies, the index starts empty and the response returns
`requiresEnrollment=true`; the previous model's embeddings are not converted to the new
model.

The `emotion` group manages SER, the Base/Large model profile, the device and the sliding
window durations. Emotion2Vec scores are not text sentiment; the four-state sentiment field
is derived from the acoustic emotion scores.

When `.gui-local.json` exists it is preferred automatically on the next start (created by
the UI "Save and apply"). When `SPEAKER_CONFIG` is given explicitly, that path always wins:

```powershell
$env:SPEAKER_CONFIG="config/base.yaml"
.\.venv\Scripts\python.exe -m uvicorn sa_app.api.app:app `
  --host 127.0.0.1 --port 8000
# benchmark one-liner example
.\.venv\Scripts\python.exe -m sa_app.cli.main --config config/base.yaml `
  --set app.mode=benchmark --set app.device=cpu --set embedding.provider=redimnet2 `
  --set search.backend=numpy --set search.metric=cosine benchmark --manifest data/manifests/test.csv
```

## External JSON contract

Python models use `snake_case`, HTTP responses use `camelCase`. Raw audio and embedding are
never logged. Every request carries an `X-Request-ID`. The pipeline collects audio load,
preprocessing, VAD, diarization, embedding, search, decision and total durations.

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

At this stage browser session-cookie authentication and role enforcement are not added. The
`/v1/*` API keeps the existing bearer-token contract while `api.auth_required` is on; the
default development/demo configuration keeps it off. Before exposing the UI to the internet,
TLS, audit retention/access policy, upload malware-content checks and the biometric data
retention policy must be added separately.
