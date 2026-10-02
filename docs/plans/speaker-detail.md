# Speaker detail page

Date: 2026-10-02
Status: planning complete; implementation has not started

## 1. Goal and success check

Today a speaker's enrollment provenance is one link away at best. `/ui/catalog?speaker=<id>`
renders a reference table (`catalog.html:205-225`) that lists a bare file name, a channel
index, a duration, a quality score and a delete button — and the enroll screen's speaker
checkboxes (`enroll.html:71-79`) are inputs, not links, so after a run there is nothing to
click. Three facts an operator needs are unreachable:

1. **Which recordings were used.** `speaker_references.source_name` is `Path.name`
   (`sa_speaker/enrollment/service.py:826`) — the bare file name with no folder, and no link
   to the data source it came from. Two recordings with the same file name are told apart
   only by `recording_id`, which is null outside GSM split registration.
2. **With which settings.** `extraction_config` and `config_fingerprint` are stored per
   reference and per profile, but only the *boolean* mismatch reaches the UI
   (`ui.py:844-848`). `docs/plans/TODO.md` already carries "Surface which extraction
   parameters a config mismatch covers" as an open item; this plan answers it.
3. **What was skipped.** `EnrollmentService.enroll` collects per-file warnings
   (`service.py:687-771`) and returns them on `EnrollmentResult.warnings`, which the batch
   result carries per speaker (`sa_speaker/types.py:88`) — but they live only in the job
   snapshot. Once the job is gone the reason a profile is thin is gone with it.

The page is complete when all of these are observed:

- `GET /ui/speakers/<id>` renders one enrolled speaker: identity, per-model profile state,
  the recordings used, the settings it was enrolled under, and the recordings that were
  skipped and why.
- The reference table names the file **and** the folder it came from, and links back to the
  registered data source when the reference still resolves to one.
- A config mismatch names the parameters that differ, not just the fact.
- The enroll screen links each inventoried speaker to its detail page, so the gap the
  operator reported is closed from both directions.
- Skipped-file warnings survive the job that produced them.
- An unknown speaker id answers 404, not a 200 with an empty page.
- Unit tests, lint, typing and the quality gate pass. No schema migration drops data.

## 2. What the data layer already holds

Verified against the current schema (`sa_speaker/persistence/database.py:11-79`) and the
repository (`speaker_repository.py`):

| Fact | Where it lives today | Reachable in the UI? |
|---|---|---|
| Recording file name | `speaker_references.source_name` | yes |
| Recording identity | `speaker_references.recording_id` (nullable) | yes |
| Channel used | `speaker_references.channel_index` | yes |
| Speech seconds | `speaker_references.speech_duration_seconds` | yes |
| Quality / activity / clipping / snr | four columns on the same row | partly (`qualityScore` only) |
| Active vs superseded | `speaker_references.active` | yes |
| Extraction settings | `speaker_references.extraction_config` | **no** |
| Settings fingerprint | `speaker_references.config_fingerprint` | as a boolean only |
| Per-model profile | `speaker_profiles` (`model_key`, `dimension`, `reference_count`) | as counts |
| Speaker created / updated | `speakers.created_at` / `updated_at` | **no** |
| Reference created / updated | `speaker_references.created_at` / `updated_at` | **no** |
| Skipped-file reasons | nowhere — job result only | no |

Two gaps are structural rather than cosmetic:

- **`created_at` is not on the dataclasses.** `SpeakerReference` (`types.py:252-272`) and
  `SpeakerProfile` (`types.py:236-248`) omit both timestamps even though every row has them.
  A page answering "when was this enrolled" cannot be built without adding the fields.
- **`enrollment_samples` is write-only.** `upsert_profile` inserts rows
  (`speaker_repository.py:404`) and nothing ever reads them; only the centroid aggregation
  path writes them at all, so in the default `multi_reference` mode the table is empty. This
  plan does not adopt that table — the reference rows already carry the same facts with more
  columns.

## 3. Data model changes

Additive only, applied through the existing `_migrate()` (`database.py:101-125`), which
already does `PRAGMA table_info` + `ALTER TABLE ADD COLUMN`. Bump the `schema_version`
metadata value from `4` alongside.

### 3.1 `speaker_references`

| Column | Type | Purpose |
|---|---|---|
| `source_relative_path` | TEXT NULL | Path relative to the data source root, POSIX-style. Null when the file did not come from a registered source (a CLI run, an upload). |
| `data_source_id` | TEXT NULL | The registry id of the source. Null under the same condition. |
| `data_source_name` | TEXT NULL | Name captured at enrolment so the page still reads sensibly after the source is renamed or removed. |

`source_name` stays as-is: it is what the retained-audio folder is keyed by and what the
existing catalog table and its test (`test_new_ui.py:1392`) rely on.

### 3.2 `enrollment_runs` (new table)

One row per enrollment run, so "which settings" means the settings *that run* used rather
than whatever the config says now:

| Column | Type | Purpose |
|---|---|---|
| `id` | TEXT PK | uuid hex, matching `JobHandle.job_id` where one exists |
| `created_at` | TEXT | ISO timestamp |
| `source_kind` | TEXT | `data_source` / `upload` / `cli` / `recording` |
| `data_source_id`, `data_source_name` | TEXT NULL | The source, when there was one |
| `settings` | TEXT | JSON: the `EnrollmentConfig` + effective `AudioConfig` + record filters actually in force |
| `model_key` | TEXT | Embedding model of the run |
| `total_speakers`, `enrolled_count`, `failed_count` | INTEGER | Outcome counters |

### 3.3 `enrollment_run_speakers` and `speaker_run_warnings` (new tables)

- `enrollment_run_speakers(run_id, speaker_id, status, is_new, file_count, speech_seconds)` —
  the per-speaker outcome. Makes "who came from that run" answerable without parsing job JSON.
- `speaker_run_warnings(id, run_id, speaker_id, source_name, reason)` — one row per skipped
  or rejected file. `reason` is the existing warning text verbatim, so nothing is re-invented.

### 3.4 Dataclasses

Add `created_at` / `updated_at` to `SpeakerReference` and `SpeakerProfile`; add
`source_relative_path`, `data_source_id`, `data_source_name` to `SpeakerReference`. Fill them
in `_row_to_reference` (`speaker_repository.py:792-814`) and `_row_to_profile`.

New repository methods, all read-only and all taking an explicit `model_key`:
`get_enrollment_run(run_id)`, `list_runs_for_speaker(speaker_id)`, `list_run_warnings(speaker_id)`.

## 4. Service changes

`EnrollmentService.enroll` already returns `warnings` (`service.py:891-901`). The gap is that
`enroll_batch` (`batch.py:204-268`) throws them away after building the item list, and
nothing writes them down. Add an optional `run_recorder` collaborator — a small
`EnrollmentRunRecorder` owning the three new tables — passed to `EnrollmentService` at
construction, mirroring how `registration_preprocessor` is already injected
(`service.py:91`, `speaker_engine.py:362`). It records the run at entry and each speaker's
outcome plus warnings at exit.

Recording the run's settings is the one place that needs care: the settings in force are
**not** `self.config`. They are the source's record filters folded through
`run_enrollment_overrides` (`sa_app/record_filters.py:100-115`) and then
`effective_audio_config` (`sa_speaker/config.py:293-310`). The recorder must therefore be
handed the already-resolved config at the point the run starts, not read it back from the
service, or the page will show settings the run did not use.

`source_relative_path` is computed where the path is known: `batch.py` entries carry
`Path` objects and `enroll` receives them, so the relative form is derived there against the
run's source root. Outside a registered source the columns stay null and the page says the
recording came from outside a registered source rather than printing an empty path.

## 5. UI

### 5.1 New route

`GET /ui/speakers/{speaker_id}` in `sa_app/api/routers/ui.py`, rendering a new
`speaker.html`. Not a nav entry — it is reached from the catalog and the enroll screen, and
`tests/unit/test_ui_shell.py` pins the panel to `_NAV_ITEMS`, so adding a panel row would
mean changing that inventory. `aria-current` on the detail page points at `catalog`, since
that is where the operator came from.

Unknown id raises `HTTPException(404)`. A speaker that exists but is inactive renders with a
notice, because soft-deleted speakers are still worth inspecting before a merge decision.

### 5.2 Content

- **Identity** — display name, id, type, active state, created/updated.
- **Profiles** — one row per `model_key`: dimension, reference count, whether it is the
  active model.
- **Recordings used** — the full reference table: source name *and* relative path, channel,
  speech seconds, activity, clipping, quality, active/superseded, added-at, and the existing
  delete action. When `data_source_id` resolves in the registry, the path links to
  `/ui/source-analysis?source=<id>&path=<subpath>`.
- **Settings** — the extraction config of the newest run that touched this speaker, each key
  beside its current value, with the differing keys marked. A speaker with no stored config
  says so instead of rendering an empty table.
- **Skipped recordings** — `speaker_run_warnings` for the speaker, newest run first, each
  with its file name and reason.
- **Retained audio** — reuse `_retained_reference_audio` and the existing
  `/ui/catalog/speakers/{id}/reference-audio/{filename}` route rather than adding a second
  playback path.

### 5.3 Entry points

- `catalog.html:208` — the detail card's heading links to the new page; the inline reference
  table stays as the quick view.
- `enroll.html:73` — the speaker id in each checkbox label becomes a link to the detail page
  alongside the checkbox. A checkbox inside a label with a nested link needs care: the link
  must not toggle the box, so it sits outside the `<label>`.
- `partials/job_detail.html` — the enrollment result's per-speaker rows link to the detail
  page, so a finished run is a way in. The batch `items[]` list is currently rendered only
  inside the raw JSON block (`job_detail.html:184`); a compact table makes it readable and
  gives those links a home.

## 6. API

- `GET /v1/speakers/{speaker_id}` — one speaker: identity, profiles, references, current
  extraction config and the mismatch diff. There is no such endpoint today; `/v1/speakers`
  is the list.
- `GET /v1/speakers/{speaker_id}/runs` — enrollment runs that touched the speaker, with
  their settings and warnings.
- Existing `GET /v1/speakers/{speaker_id}/references` gains `sourceRelativePath`,
  `dataSourceId`, `createdAt` in `serialize_reference` (`serializers.py:30-45`), additive.

The new detail endpoint reads the database and never the filesystem, so it does not take a
runtime lease beyond the repository handle — matching `list_speaker_references`
(`routers/speakers.py:288-295`).

## 7. Tests

Unit, no model downloads:

- Migration: a database created by the previous schema gains the new columns and keeps its
  rows; `schema_version` advances.
- `add_reference` round-trips the three new source columns; a reference without a source
  stores nulls.
- Run recorder: a batch run writes one run row, one row per speaker, and one warning row per
  skipped file; the stored settings equal the *filtered* config, not the base config.
- Detail route: 404 for an unknown id; renders identity, references with paths, the settings
  table and the skipped list for a speaker that has all four.
- Config mismatch names the differing keys, and names none when they agree.
- Enroll and catalog links point at the new route; the enroll speaker link does not toggle
  its checkbox.
- i18n: every new catalogue key exists in both locales, and no template references an unknown
  key — `tests/unit/test_ui_i18n.py` already enforces both.

## 8. Documentation

- `docs/interface/api-and-ui.md` — the new screen under "Birincil operatör akışı" and the two
  endpoints under "Temel endpointler".
- `docs/engines/enrollment-and-persistence.md` — what a reference row now records, and that
  run settings are stored as resolved rather than as configuration defaults.
- `docs/plans/TODO.md` — remove "Surface which extraction parameters a config mismatch covers"
  in the same commit, since this plan implements it.
- On completion this plan file is deleted and its delivered behaviour is recorded in the
  cluster documents above, per `docs/plans/README.md`.

## 9. Implementation order

1. Schema migration and the dataclass/repository field additions — no behaviour change yet.
2. `serialize_reference` fields and the reference-table columns.
3. `EnrollmentRunRecorder` plus the `enroll_batch` wiring, with the settings resolved at the
   run's start.
4. `GET /v1/speakers/{id}` and `/runs`; extend `/references`.
5. `/ui/speakers/{id}` with the four content blocks.
6. Entry points: catalog, enroll, job result.
7. Docs, the TODO removal, and this file's deletion.

Each step is independently committable and testable, so the page can land before the run
history if the operator needs it sooner.

## 10. Verification commands

```bash
.venv/bin/python -m pytest tests/unit
.venv/bin/python -m ruff check .
.venv/bin/python -m mypy
```

## 11. Non-goals

- No audio playback beyond the retained-audio control that already exists.
- No re-enrollment triggered from the detail page; the page explains, it does not act.
- No editing of extraction settings — the settings are a record of what happened.
- No change to reference selection, aggregation or quality scoring.
- No export of speaker provenance to an external format.

## 12. Open risks

- **Reference paths may be unreadable later.** A relative path is resolved at page render
  time; the file may have moved or the source may have been removed. The page must degrade
  to showing the recorded path without a link, never to an error.
- **Run settings are a snapshot of resolved config, not a promise of reproducibility.** If
  the model or a dependency changes, re-running with the stored settings will not reproduce
  the original vectors. The page should not imply otherwise.
- **Warning text is stored verbatim.** It is written by the enrollment code and will drift as
  that code changes. It is a historical record and is rendered as text, never parsed.