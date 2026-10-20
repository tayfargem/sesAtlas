# Enrollment and persistence

Status verified: 0.116.13 working tree (2026-10-17)

## Enrollment validation

`EnrollmentService`, for every request:

1. Verifies that at least one audio file is present; it does not enforce a fixed file count.
2. Passes every file through the audio preprocessor with the `enrollment` scope (pre-flight,
   duration policy and analysis window apply only in this step).
3. Checks the single-stream requirement.
4. Computes the real speech duration in every file with VAD.
5. Appends a file that fails a condition as a warning, logs it and skips it; the remaining
   files continue (a single faulty file does not stop the enrollment).
6. The speech lower bound (`min_total_speech_seconds`) must be met; when the upper bound
   (`max_total_speech_seconds`) is exceeded, only the first `max_total_speech_seconds` of
   speech is used (a constraint, not an enrollment error).
7. Embeds the speech segments separately.
8. Records the file name, SHA-256 and speech duration as metadata.

The default total speech range is 20–180 seconds. A single file can be enough; when several
files are uploaded the durations add up. Silence does not count towards the duration
condition. Files skipped during enrollment (too short/small, over the duration limit,
clipping, no usable speech in the embed) come back in the `EnrollmentResult.warnings` list as
`{file_name}: {reason}`; if every file is skipped the enrollment is rejected with a "no
usable audio" error.

## Hard registration filtering

`enrollment.hard_filtering` (default `false`) hardens the pre-registration filter with a
single switch and is designed to eliminate **tele-secretary/robot announcements** in phone
call archives:

- Recordings shorter than `enrollment.hard_filter_min_seconds` (default `120`) are skipped
  (reported in `EnrollmentResult.warnings` with a `TOO_SHORT` warning); short announcements
  or empty recordings do not waste profile intake.
- Only the last `enrollment.hard_filter_tail_seconds` (default `60`) of every remaining
  recording is analyzed; real human speech is targeted instead of the robot speaking at the
  start of the call.

While the switch is on, the enrollment pipeline uses an effective window independent of the
audio processing settings: `min_file_duration_seconds =
max(audio.min_file_duration_seconds, hard_filter_min_seconds)`, `analysis_window_origin =
tail`, `analysis_window_seconds = hard_filter_tail_seconds`. This effective window is applied
through `enrollment.preprocessor` without modifying the audio processing settings themselves;
the main analysis path (identify/verify/process) is never affected — the filter runs only
during **speaker enrollment**. GSM folders, data sources, bulk enrollment and single uploads
all use the same enrollment preprocessor, so they inherit the rule together. When it is off,
the audio processing settings are used unchanged (behaviour does not change).

The Enroll screen exposes this rule through its **quick settings** panel: in the single,
bulk and multi-speaker registration modes a single "hard registration filtering" switch
makes `hard_filter_min_seconds` (default 120) and `hard_filter_tail_seconds` (default 60)
editable. The setting is not registration-type specific; it is an application setting valid
for every enrollment path, and it is saved into the configuration with
`POST /v1/config/save` and applied to the running application immediately. While an
enrollment or benchmark job is running the panel is locked (a settings change waits for the
job to finish), and when an enrollment fails the fields fall back to the saved values with
the failure reason shown in the status line.

A valid combination requires `hard_filter_min_seconds >= hard_filter_tail_seconds`;
otherwise the configuration is rejected. While hard filtering is on, the embedding
provenance fingerprint reflects the effective tail window; changing this setting shows a
mismatch badge on existing enrollments (re-enrollment is required).

## Robot/IVR reserve profile

A profile for a phone robot or IVR can be enrolled with `speaker_id=ROBOT`. This reserve
identity is stored in the catalog automatically with the `ROBOT` label, separate from normal
human profile labels. The label can be verified with `POST /v1/speakers/ROBOT/tag`; the
reserve profile cannot be turned back into a `HUMAN` label. The label is the base metadata
that will separate human speaker candidates from robot detection; without it, threshold and
algorithm behaviour still uses the current matching rules.

## Recording-based registration (multi-speaker split)

When `enrollment.register_recordings_split` (default `false`) is on, a single audio recording
is first passed through the VAD·diarization intersection via
`EnrollmentService.enroll_recording`, and every detected speaker is enrolled as a separate
"persona":

- Persona identities are derived deterministically from the recording: `544111_s1`,
  `544111_s2`, … (`registration_id_suffix`, default `_s`). When only **one** speaker comes
  out, `split_applied` is `false` and the plain recording id (`544111`) is used.
- Personas are ordered by total speech duration; at most `registration_max_personas`
  (default 4) speakers are enrolled, the rest are skipped and a warning is returned.
- A persona whose total speech stays below `registration_min_persona_speech_seconds`
  (default 2 s) or `min_reference_speech_seconds` (default `enrollment.min_reference_speech_seconds`
  = 2 s) is reported as `SKIPPED` (very short, high-ambiguity moments do not pollute the
  profile).
- Re-running the registration (`rerun`) with the same recording id **appends** to the
  existing persona ids (references are appended to the same persona). When an id belongs to
  another recording it falls to a unique `-xxxx` suffix. Centroid aggregation stores no
  reference rows, so there the deterministic identity pattern itself documents ownership.
  Before an id is reused, each new diarized cluster is anchored to the stored voices of
  this recording's personas: the cluster centroid is matched against the persona's stored
  reference embeddings (or profile centroid in centroid mode) by cosine similarity, and a
  match at or above `registration_rerun_match_threshold` (default 0.6) reuses that persona's
  id. A cluster below the threshold never takes an existing persona's id — it registers
  under the next free `_{suffix}n` slot instead, so a rerun whose clustering re-orders the
  speakers can no longer merge two people into one persona.
- `registration_split_analysis` (default `tail`) selects the window the split analysis uses:
  `tail` reuses the hard-filter window (skips short recordings, reads only the tail); `full`
  analyzes the whole recording. This switch is independent of `hard_filtering`.

Registration uses the same core path everywhere:

- API: `POST /v1/enrollment/recording` (multipart: `audio_file`, optional `recording_id` and
  `display_name`).
- CLI: `register-recording <files…>` (a single file takes `--recording-id`; a folder
  enrolls every audio inside it one by one under the file name stem as the recording id, and
  the index is built once at the end).
- GSM: the `enroll-gsm --split` command and `POST /v1/enrollment/gsm-enroll` with
  `split: true` in the body; phone-based selection is preserved and every recording is split
  into its own speakers under the `{phone}_{file_name}` id. The GSM inventory on the Data
  Sources screen offers the same "registration mode" choice (`gsmMode: "split"`). A single
  recording caught by the duration/size pre-flight or without speech does not stop the bulk
  run: the reason is written into `warnings`, a report with an empty persona list is
  returned, and the flow moves to the next file.
- UI: the "Multi-speaker registration" mode posts a FormData to the same endpoint.

When diarization is disabled or `diarization.max_stream_seconds` is exceeded, no split
happens; the recording is enrolled as a single speaker under the plain id (`split_applied`
is `false`).

## Bulk enrollment

Bulk enrollment supports three input forms:

- Directory: the folder name directly under the root is the `speaker_id`, and the supported
  audios inside it are that speaker's references. Sub-folders are scanned too.
- CSV: uses the required `speaker_id,path` and optional `display_name` columns. Relative
  audio paths are resolved against the directory the CSV lives in.
- Registered data source: processes all, the first N, or user-selected speakers from a folder
  or compatible SQLite source on the server side; nothing is re-uploaded to the browser.
  While the inventory is scanned the list shows a "scanning" state and the submit button is
  locked; on error the list can retry.

The same audio path cannot be assigned to two different speakers, and conflicting
`display_name` values for the same speaker are rejected by manifest validation. Enrollment
errors are reported per user; one user's error does not stop the others. The JSON report
holds totals, successful and failed user counts, and each user's result.

Before a run starts the UI shows a **pre-flight summary**: how many speakers and files will
be enrolled, the scope (uploaded folders / all speakers / alphabetical first N / selected
speakers / GSM phones) and the first eight identities. Bulk enrollment asks for confirmation
with this summary; in "pick from list" mode an empty selection or a scanning inventory blocks
submission. The speaker list can hold thousands of people, so it offers a search box,
"Select all" / "Deselect all" and a live selection counter; the GSM phone list uses the same
controls. The selected files list shows the total size, the speaker folder count, the folder
path, a per-file remove button and a note that unsupported files are skipped.

Large bulk runs can be stopped and paused: the enrollment pipeline takes a
`JobHandle.checkpoint()` between speakers. The **job strip** in the fixed header on every
page shows the phase label, progress and Pause/Resume/Stop controls; the controls are applied
to that job's record through `POST /v1/jobs/{jobId}/pause|resume|stop` (the legacy
`/v1/jobs/pause|resume|stop` still act on the primary job) and switching page or tab does not
hide them. During the upload phase the controls are disabled; they activate at the first
checkpoint. A job with `controllable=false` returns `409` for these controls. A paused job
waits at the next checkpoint (no new heavy job can start), a stopped job closes at the next
checkpoint with `409 JOB_CANCELLED`; the speakers completed until then stay enrolled in the
catalog, the rest are not processed. `/v1/enrollment/batch` reports the file-upload and
speaker-enrollment phases as separate `phase` values (`upload`, `enroll`), so the percentage
bar does not jump backwards between the two phases.

## GSM stereo folder enrollment

GSM call archives consist of phone-number-named sub-folders (for example `05559112233`) and
the stereo recordings inside them. Recording file names carry a direction token:
`…_gelen_…` (incoming), `…_giden_…` (outgoing) or `…_bilinmiyor_…` (unknown).

The phone folder is walked **recursively**, because a call-recording export usually keeps its
files in a sub-directory (`05559112233/raw_wav_files/…`). The container directory is
transparent: the recording is still written to the phone number, and no speaker is produced
for the container's name. Every phone folder is searched within its own subtree, so a
recording cannot be assigned to a neighbouring number. Only the first-level phone folders
matter.

The default enrollment mode is **channel selection by file-name token** (while channel
separation is off):

- `gelen` (incoming) → left channel (0) is the **customer**, right channel (1) is the call
  center.
- `giden` (outgoing) → right channel (1) is the **customer**, left channel (0) is the call
  center.
- Files with `bilinmiyor` (unknown) or no direction token are skipped.

This way all `gelen` and `giden` files of one phone number collect into the **same customer**
speaker (from different physical channels); by default only the customer is enrolled. The
call-center side (`cc`) is enrolled only when `cc` is added to `enrollment.gsm_extract_roles`
(the default of `gsm_extract_roles` is `["customer"]`).

**Enrollment** (`entries_from_gsm_directory`, default mode): for every labelled stereo file
the customer channel is appended to the `{phone}_customer` entry and the call-center channel
to `{phone}_cc` (`channel_index` is 0 or 1 depending on the file). The `recording_id` is
written as `{phone}/{file}`. Unlabelled/mono/unreadable files are skipped as
`SKIPPED_UNKNOWN` / `MONO_SKIP` / `ERROR`.

The optional **channel-separation mode** (`enrollment.gsm_use_channel_sides: true`) is the
legacy behaviour. Left/right channels are separated by a majority vote across the folder;
valid recordings collect into the `{phone}_left_{role}` and `{phone}_right_{role}` speakers.
Recordings with `|correlation| >=` `gsm_max_correlation` (default `0.95`) count as `CROSSTALK`, files with
two or fewer channels as `MONO`, unreadable ones as `ERROR`. When the
`audio.min_file_duration_seconds` / `audio.min_file_size_bytes` pre-flight rules apply,
skipped recordings are written into the report with `TOO_SHORT` / `SMALL_FILE` status (a
skip, not an error).

`CROSSTALK` recordings are not dropped: both channels carry the same conversation, so there
is no side to separate — the channel index is `None`, the entry is appended to the
`{phone}_mono` speaker, and `AudioPreprocessor.streams` merges the tied channels to mono (see
[audio-and-vad.md](audio-and-vad.md)). `MONO` and `ERROR` recordings are not enrolled.

CSV report columns: `phone_number,file,direction,left_energy,right_energy,
left_speech_seconds,right_speech_seconds,correlation,status,vote,left_role,right_role,note`
(`direction`: gelen/giden).

CLI (default mode):

```bash
sesatlas --config config/base.yaml analyze-gsm --directory data/gsm \
    --output reports/gsm-analysis.csv
sesatlas --config config/base.yaml enroll-gsm --directory data/gsm \
    --output reports/gsm-enrollment.json
# enroll the call-center side too:
sesatlas enroll-gsm --directory data/gsm --extract-roles customer,cc
# legacy channel-separation mode:
sesatlas enroll-gsm --directory data/gsm --use-channel-sides
```

API: `POST /v1/enrollment/gsm-analyze` (`directory`, optional `csvOutput`) and
`POST /v1/enrollment/gsm-enroll` (`directory`, optional `phoneNumbers` selection). Both
endpoints are subject to the `api.allowed_data_roots` restriction. Without `csvOutput`
the analysis report lands under `paths.reports` (default `reports/`) in a per-run
`gsm-analysis-<timestamp>-<id>.csv`, so concurrent analyses never overwrite each other.
With `split: true` the
same endpoint registers by diarization instead of channels (see "Recording-based
registration"); the CLI counterpart is `enroll-gsm --split`.

### Data-source integration (folderLayout)

GSM folders can also be managed directly from the Data Sources screen. The `folderLayout`
field of a folder source record decides the layout:

- `flat`: current behaviour; every sub-folder is one speaker.
- `owner` (owner-anchored): every sub-folder names one owner, but its recordings may hold
  other parties too (a phone call). Each recording is diarized, the persona voiceprints are
  clustered across the whole folder, and the cluster present in the most recordings is taken
  to be the owner — in a folder named after one person, that person is the constant party.
  The owner's speech becomes the references; every other cluster is reported as skipped in
  the run warnings, so a mixed call cannot contaminate the profile. Without a diarizer the
  whole recording is enrolled as the owner with a warning. The clusters are joined at
  `enrollment.owner_cluster_similarity` (default `0.5`); persona minimums and the persona cap
  reuse `registration_min_persona_speech_seconds` and `registration_max_personas`.
- `gsm`: sub-folders are phone numbers; every recording picks the customer/call-center
  channel from the gelen/giden token in its file name (default mode). With
  `gsm_use_channel_sides: true` the stereo left/right channels count as separate speakers.
- `auto` ("detect automatically"): during preview, the audio headers of the first
  sub-folders and a short channel-correlation sample are inspected, and the file names are
  searched for `gelen`/`giden`/`bilinmiyor` tokens. When ≥80% of the inspectable sub-folders
  are stereo with distinct speakers **or** name-labelled, `gsm` is recommended; otherwise
  `flat`. The chosen concrete value is written to the record.

Registration statistics report `phoneCount` for GSM sources, and `speakerCount` equals the
phone count (by default only the customer is extracted; when `gsm_extract_roles` includes
both, the estimate doubles). Exact valid/skipped counts are produced by the GSM analysis
running behind the Preview or inventory endpoint. Within one source only the selected layout
is processed: unlabelled/mono sub-folders are left out of enrollment and shown in the
warning list.

Related endpoints: `GET /v1/data-sources/preview-speakers?layout=auto|flat|owner|gsm`,
`GET /v1/data-sources/{id}/inventory` (returns `phones` + `warnings` for GSM),
`POST /v1/data-sources/{id}/enroll` (the selection is per phone) and the `folderLayout`
field in the `POST /v1/data-sources` / `PATCH /v1/data-sources/{id}` bodies.

Every folder source can additionally carry a **record-filter quick set** (`recordFilters` on
the source record: `minDurationSeconds`, `minSizeBytes`, `maxDurationSeconds`,
`overDurationPolicy`, `cropOrigin`, `cropSeconds`). Empty fields follow the global `audio`
configuration; the saved values are stored on the source record and applied to every
enrollment run started from that source. The quick set replaces the base `audio` values; the
standard enrollment folds (`effective_audio_config`'s hard-filter base and forced tail
window) still take priority on top. The `/ui/enroll` screen edits this quick set
(`POST /ui/enroll/filters`) and previews the net effect of the form values live.

For long call recordings `audio.over_duration_policy: truncate` is recommended; otherwise
files exceeding the limit count as `ERROR`. When a single channel of a GSM number holds many
long calls, the `enrollment.max_total_speech_seconds` upper bound (default 180 s) is reached.

On a speaker with many files (for example a GSM channel), when
`enrollment.spread_sampling` is on the audio is collected in a spread manner: at most
`enrollment.spread_per_file_seconds` (default 12 s) of real speech is taken from the first
`enrollment.spread_window_seconds` (default 30 s) of every file, and these samples rotate
round-robin across the files. The 180-second budget fills by sampling little and often from
as many files as possible; when the budget is not filled in the first round, the run
continues with the next windows (for example each file's seconds 30–60). For single-file
speakers the whole file is used, and only the last file is shortened to fit 180 s.

## Two-level centroid

The segment embeddings of one reference file are averaged with speech-duration weights:

```text
reference_centroid = normalize(sum(duration_i × embedding_i) / sum(duration_i))
```

The different selected reference embeddings are averaged with **quality-score weights**
(the same active subset used for search) and normalized again:

```text
speaker_profile = normalize(Σ(quality_i × reference_centroid_i) / Σ quality_i)
```

In `aggregation=centroid` mode there is no reference-level step at all: the usable
segment embeddings are aggregated once, weighted by speech duration, and stored as the
single speaker centroid. The reference-level quality weighting then applies separately in
`multi_reference`/`sub_center` modes, where re-enrollment appends references and
`select_active_references` recomputes both the active set and the centroid from it.
Because the two levels weigh different things, one long GSM call does not dominate a
multi-reference profile (quality gates first), and file splitting does not inflate it
(the active-set selection and the quality weights cap that).

`enrollment.aggregation=multi_reference` stores the reference embeddings, determines the
active subset with quality/diversity selection, and combines reference + centroid evidence
during search. `aggregation=centroid` stores only the speech-duration-weighted speaker
centroid; it deletes the old reference-level evidence and the index works with centroid
evidence only.

## Sub-center profiling

`enrollment.aggregation=sub_center` stores all reference embeddings like `multi_reference`
and builds **sub-centres** on top of them during search. The active references are partitioned
deterministically with the farthest-pair method; for every partition a speech-duration
weighted, L2-normalized sub-centre centroid is computed:

```text
sub_center_i = normalize(sum(duration_j × embedding_j) / sum(duration_j))   (j ∈ partition i)
```

The partitioning produces at most `enrollment.max_sub_centers` (default 3, range 1–8)
sub-centres per speaker. Splitting stops when a partition's diameter (1 − the closest pair
similarity) falls below `enrollment.sub_center_split_threshold` (default 0.15) or when a
partition holds a single embedding. When the references do not separate enough, it falls
back to one centre; this is a safe fallback and keeps the search deterministic. The same
input always produces the same sub-centres.

Sub-centres are stored in the `speaker_sub_centers` table ordered by `sub_index`,
L2-normalized on write, and `upsert_sub_centers` increments `catalog_revision` only on real
change (rewriting identical sub-centres is a no-op). When `select_active_references`,
`upsert_profile`, a merge or a reference deletion changes the active reference set, stale
sub-centres are cleaned atomically; on index rebuild `ensure_profile_sub_centers` regenerates
them from the current active references. Read-only `get_profile`/`list_profiles` do not
change the revision.

During search the sub-centres are added to the centroid index as candidate vectors, merged
into their speaker, and the centroid evidence is computed as the speaker's best sub-centre
score (see [similarity-and-search.md](similarity-and-search.md)). FAISS carries
`scoring_version=3` and the `profile_mode` metadata; when the on-disk index's profiling mode
disagrees with the configuration the index is rebuilt automatically. When returning to a mode
other than `aggregation=sub_center`, the stored sub-centres are cleared with
`clear_sub_centers` and the index is rebuilt.

## SQLite schema

| Table | Purpose |
|---|---|
| `speakers` | Stable internal ID, external ID, display name and active state |
| `speaker_profiles` | Model key, dimension, normalized float32 embedding BLOB, checksum and reference count |
| `enrollment_samples` | Source name, audio SHA-256 and speech duration; no raw audio by default |
| `speaker_references` | Multi-reference embeddings, quality/activity/clipping measures, active selection and the source the audio came from (`source_relative_path`, `data_source_id`, `data_source_name`) |
| `speaker_sub_centers` | Sub-centre embeddings (`profile_id`, `sub_index`, BLOB SHA-256) |
| `enrollment_runs` | Identity and source of an enrollment run and its **resolved** settings |
| `enrollment_run_speakers` | Per-speaker outcome inside the run (`status`, `is_new`, file/speech counts) |
| `speaker_run_warnings` | Recordings the run skipped, with reasons; survives after the job record is gone |
| `metadata` | `schema_version` and `catalog_revision` |

Embeddings are stored as little-endian `float32` BLOBs protected by BLOB SHA-256. The schema
version is `5`. Upgrades are additive and applied at open time (`database.py:_migrate`):
a missing `extraction_config` / `config_fingerprint` on `speaker_profiles` and
`speaker_references`, a missing `snr_db` or `source_relative_path` / `data_source_id` /
`data_source_name` on `speaker_references`, a missing `speaker_type` on `speakers`, and
missing tables such as `speaker_sub_centers` are added in place; no rows are dropped. The
SQLite file is never added to Git; it holds biometric profiles.

`source_relative_path` is the audio's POSIX-style path relative to the source root; on a
reference that did not come from a registered source (CLI, upload) all three columns are
empty and the speaker detail page says "not from a registered source". The path is a snapshot
from enrollment time: when the file has moved or the source was removed, the page shows plain
text, not a link.

`enrollment_runs.settings` holds the **resolved** settings: the source's record filters
(`run_enrollment_overrides`) folded in, then `effective_audio_config` applied. Reading back
the live configuration would record settings the run did not use. This is not a
reproducibility promise: with a changed model or dependencies, re-running with the same
settings does not reproduce the original vectors.

## Embedding provenance (extraction configuration)

During enrollment the critical parameters that directly affect the embedding (windowing
`window_seconds`/`window_hop_seconds`/`max_query_windows`/`min_segment_seconds`, pre-processing
`target_sample_rate`/`channel_mode`, VAD `threshold`/`min_speech_duration_ms`/
`min_silence_duration_ms`) are written as JSON into the `extraction_config` column, and a
short fingerprint into `config_fingerprint`. The speaker catalog compares this fingerprint
with the current configuration and, on mismatch, shows a per-row ⚠ badge on `/ui/catalog`
plus a warning band at the top of the page. On old enrollments the columns are empty and
count as compatible; clearing the warning requires re-enrolling the person with current
settings.

`extraction_config_diff` (same module) compares the stored and current configurations
**key by key**: `mismatched_speaker_ids` only says "mismatch", this one tells *which*
parameters differ. A key stored but no longer present in the configuration is also listed
without a `current` value, so removing a setting stays visible. `/v1/speakers/{id}` and the
speaker detail page show this table.

## Speaker detail page

`/ui/speakers/{id}` shows one speaker's enrollment provenance: identity, per-model profile
status, **the recordings used** (file name *and* path relative to the source root, channel,
duration, activity, clipping, quality, added-at, active/unselected), **enrollment settings**
(that speaker's latest reference's own `extraction_config` values next to the current
configuration, with differences flagged), **enrollment runs** and **skipped recordings**
(with the reason the run gave). A stored path is a snapshot: when the file has moved or the
source was removed the page shows plain text instead of a link, and a reference that did not
come from a registered source says "not from a registered source".

An unknown speaker returns 404. A passive (soft-deleted) speaker renders with a warning:
reviewing the enrollment is valuable before a merge or restore decision. The page is not a
navigation entry; it is opened from the catalog, the enroll screen and a finished job's
result. The catalog's inline reference card remains a quick view and links to the detail
page.

The side panel marks the `catalog` entry, because the operator arrives from there.

## Re-enrollment and model safety

Enrollment with the same external ID and the same `model_key` atomically replaces the profile
and the sample metadata. In `aggregation=centroid` mode the fit also clears the speaker's
reference rows (`speaker_references` / sub-centres are recomputed) and the enrollment result
carries a warning naming how many previously stored samples stopped contributing; in
`multi_reference`/`sub_center` modes re-enrollment **appends** references and
`select_active_references` re-selects the active set and recomputes the centroid — the old
references are not purged, so a re-enrollment cannot silently drop stored samples. A
different model is a separate profile row. One model's embedding is
never converted into another model's space; switching models requires re-enrollment.

This split is the deliberate semantic, not an accident: `centroid` mode stores a single
voiceprint, so a re-enrollment is a fresh fit over the new audio and **replaces** the stored
evidence (with the warning above so the drop is never silent); `multi_reference`/`sub_center`
are evidence-accumulating modes, so a re-enrollment **appends** and re-selects the active set.
The alternative — always accumulating, even in centroid mode — was considered and rejected: it
would let a single new recording's centre drift away from the voiceprint the operator last
reviewed, without the replace warning that makes the change visible.

Deletion is a soft delete setting `speakers.active=0`, after which the search index is rebuilt
from the active profiles. Physical destruction of the data — a data-destruction request such as a
"right to be forgotten" — is a separate, explicit purge: `POST /v1/speakers/{id}/purge` (or the
"purge permanently" button on a soft-deleted speaker's detail page) removes the speaker row, its
profiles, references, sample metadata, sub-centers, run-history rows naming the speaker and any
legacy retained-audio folder under `paths.enrollment`, then rebuilds the index. The purge is
irreversible and works on active and soft-deleted speakers alike; its response summarizes what
was removed so the erasure can be recorded. The intended operator sequence is soft delete →
review → purge.

## Search consistency

Every profile change increments `catalog_revision`. The FAISS sidecar carries this revision.
At startup the model, dimension, metric, normalization, vector count and revision are checked
together. Rebuilding only the FAISS file does not create a missing model profile.

## Reference playback

Enrolment does not copy audio. Each `speaker_references` row records where its audio came
from — `source_relative_path` plus the `data_source_id`/`data_source_name` of the registered
source, when the enrolment ran through one — and the speech ranges the reference covers in
`speech_segments` (a JSON list of `[start, end]` second pairs). Every enrolment path records
them: single-speaker enrolment (`enroll`, per file and channel; spread-sampled windows carry
their offset so the positions stay file-relative), owner-folder registration
(`enroll_owner_recordings`) and multi-speaker recording registration (`enroll_recording`, the
persona's diarization∩VAD ranges).

Playback — the duplicate report's listen control, a job's match table and the speaker detail
page — resolves a reference's original file through the source registry and streams it from
`/v1/data-sources/{id}/audio?path=…`, seeking to the recorded range. A reference only plays
while it still names a registered source whose file is present; the UI says "no linked
recording" instead of offering a dead control. Seconds are positions in the **original file**:
whenever preprocessing crops the head — a tail-positioned analysis window
(`analysis_window_origin: "tail"`, including the hard-filter tail window) — the crop offset
is carried on the preprocessed stream and folded into the recorded ranges, so playback seeks
the true file position. Uploads enroll from a temporary file that is deleted afterwards, so
uploaded references carry no link and are not playable.

The `data/enrollment` store (`paths.enrollment`) now only holds audio copied by versions
before 0.105.0; `enrollment.store_reference_audio` is a deprecated no-op that stays in the
schema so saved configurations keep loading. Purge still erases the folder, and the
`library-store` source still resolves paths inside it.

## Alternative persistence designs

- PostgreSQL + `pgvector`: multi-process service and central transaction needs.
- Object storage + metadata DB: keeping raw references with a separate lifecycle.
- Encrypted BLOB / OS key store: against device-loss risk.
- HSM/TEE-based matching: high-security biometric scenarios.
- Event log + re-indexing: audit and multi-service architecture; unnecessary complexity for
  the PoC.

## Package boundary

See [README.md](README.md#package-boundary-and-the-speakerengine-facade) for the
`sa_speaker` package boundary and the `SpeakerEngine` facade.
