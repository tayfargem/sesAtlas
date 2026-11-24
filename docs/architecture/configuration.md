# Configuration Profiles (shipped yaml layout)

Status verified: 0.129.0 working tree (2026-11-24)

> **Shipped files:** `config/base.yaml` (full schema), `config/application-docker.yaml`
> (Docker env-var relocation via `${SPEAKER_DATA_DIR:-/data}` / `${SPEAKER_MODEL_DIR:-/models}`),
> `config/application-callcenter.yaml` (robust call-center telephony) and
> `config/demo.yaml` (deterministic fake providers — weight-free demos and tests).

## Override syntax

Both forms are supported (recommend `--set` for scripts, sugar for ad-hoc shells):

```bash
--set key.subkey=value          # preferred, e.g. --set search.metric=cosine
--key.subkey value               # sugar, e.g. --search.metric cosine
--set benchmark.models=a,b,c     # lists as comma-separated; also accepts YAML [a, b]
```

`app.mode` is an inert legacy key: it stays in the schema only so old saved configs keep loading, and **no code path reads it**. It does not select a profile or a pipeline stage; do not use it in
launch commands (the real switches are the per-section keys such as `search.metric`, `diarization.enabled`, `embedding.provider`).

Nested mappings are deep-merged; lists/scalars are replaced before Pydantic `ApplicationConfig` validation (`src/sa_app/config/loader.py: _apply_overrides`). Types are inferred via `yaml.safe_load`
(`true`/`false`, ints, floats, `null`). Unknown dotted keys fail with `extra="forbid"`.

All wrappers (`sesatlas`, `scripts/rebuild_index.py`, `scripts/calibrate_threshold.py`, `scripts/prepare_dataset.py`) accept `--set` / sugar plus `--config` (default `config/base.yaml`).
`SPEAKER_CONFIG` still selects a file; `.gui-local.json` (UI “Save and apply”) is auto-preferred unless `SPEAKER_CONFIG` is set (`loader.py: _resolve_default_config`). The default config path is
CWD-relative first (a local override), with a fallback to the checkout root's `config/base.yaml` so `uvicorn` works from any directory in a source tree. The writable `.gui-local.json` and the CLI's
`reports/…` outputs stay CWD-relative; relocate data and model paths with `paths.*` / `SPEAKER_DATA_DIR` / `SPEAKER_MODEL_DIR` rather than by changing CWD.

## Call-center profile

`config/application-callcenter.yaml` applies these deltas on top of `base.yaml`:

- `audio.channel_mode: split_channels` + `audio.prefer_channel_separation: true` — stereo channels are kept separate instead of downmixed to mono.
- `channel_role.enabled: true` — identifies which stereo channel carries our side (dynamic TTS IVR announcement + agent) by scoring sliding windows from the un-trimmed recording head against IVR voice reference embeddings (the enrolled `ROBOT` profile or `channel_role.references_dir`). Calls with low confidence or narrow channel margin return `UNDETERMINED` rather than guessing. Scope: initial pre-transfer leg (mid-call transfers or forwarding may swap or mix channels).
- `audio.analysis_window_origin: tail` + `audio.analysis_window_seconds: 180` — enrollment processes only the last 3 minutes, so the opening IVR announcement is not enrolled into human speaker profiles.
- `audio.max_duration_seconds: 1800` + `over_duration_policy: truncate` — recordings up to 30 minutes; the truncation policy remains the last resort.
- `diarization.enabled: true`, `min_speakers: 2`, `max_speakers: 6` — applies when a single-stream (mono) recording is processed; split stereo streams skip diarization because channels already separate speakers physically.

The `analysis_window_*`, `max_duration_seconds`/`over_duration_policy` and `min_file_duration_seconds`/`min_file_size_bytes`/`skip_policy` values in this profile apply only during **speaker enrollment**; single-file inference, channel-role detection, emotion analysis and benchmark read the un-trimmed audio head/file without these enrollment rules. The benchmark examples below set `audio.max_duration_seconds=25` for exactly that reason: to shorten the enrollment phase.

Equivalent one-liner:

```bash
sesatlas --config config/application-callcenter.yaml identify sample.wav
```

## One-line launch equivalents

Base is `config/base.yaml`:

```bash
# default (old application.yaml) – no overrides
sesatlas --config config/base.yaml identify sample.wav
uvicorn sa_app.api.app:app  # SPEAKER_CONFIG defaults to base.yaml / .gui-local.json
```

### Benchmark

```bash
sesatlas --config config/base.yaml \
  --set app.device=cpu \
  --set paths.database=data/database/benchmark.db --set paths.index=data/indexes/benchmark.faiss \
  --set audio.prefer_channel_separation=false --set audio.max_duration_seconds=25 \
  --set embedding.provider=redimnet2 --set embedding.model=b2 --set embedding.device=cpu \
  --set emotion.enabled=false --set emotion.device=cpu \
  --set search.backend=numpy --set search.metric=cosine --set search.on_mismatch=rebuild \
  --set enrollment.aggregation=centroid --set enrollment.min_total_speech_seconds=2.0 \
  --set benchmark.enabled=true \
  benchmark --manifest data/manifests/test.example.csv

# dotted sugar equivalent
sesatlas --config config/base.yaml --app.device cpu \
  --paths.database data/database/benchmark.db --embedding.provider redimnet2 --search.backend numpy \
  benchmark --manifest data/manifests/test.example.csv

# API/dashboard via Makefile
make benchmark CONFIG=config/base.yaml
# prepare-dataset now needs explicit benchmark overrides:
python scripts/prepare_dataset.py data/source --config config/base.yaml \
  --set embedding.provider=redimnet2 --set search.backend=numpy
```

### Benchmark Turkish (benchmark + 2 deltas)

```bash
sesatlas --config config/base.yaml \
  --set app.device=cpu \
  --set paths.database=data/database/benchmark-turkish.db --set paths.index=data/indexes/benchmark-turkish.faiss \
  --set audio.prefer_channel_separation=false --set audio.max_duration_seconds=25 \
  --set embedding.provider=redimnet2 --set embedding.model=b2 --set embedding.device=cpu \
  --set emotion.enabled=false --set emotion.device=cpu \
  --set search.backend=numpy --set search.metric=cosine --set search.on_mismatch=rebuild \
  --set enrollment.aggregation=centroid --set enrollment.min_total_speech_seconds=3.0 \
  --set benchmark.enabled=true \
  benchmark --manifest data/manifests/turkish.csv
```

### Demo (deterministic fake providers, for tests)

`config/demo.yaml` swaps VAD, diarization, embedding and emotion for their deterministic fake providers, so the whole pipeline runs without any model weights or optional runtimes. It also sets
`api.inference_executor: inline` so every analysis runs in-process — deterministic tests stay fast and hermetic, without spawning child processes; production profiles (base/application-*) keep the
default `subprocess` isolation. The provider values accept `fake` in validation only; the settings page deliberately no longer lists them — the demo profile is the supported way to get a fake run.

The profile pins the weight-free operational switches too: `app.device=cpu`, the NumPy search backend (`cosine`, `on_mismatch=rebuild`), relaxed audio/enrollment gates for short demo files, and the
`data/database/demo.db` / `data/indexes/demo.faiss` catalog so a demo run never touches the production one. That makes it a one-liner — `make run-demo` (UI) or:

```bash
sesatlas --config config/demo.yaml identify sample.wav

SPEAKER_CONFIG=config/demo.yaml \
  python -m sa_app.cli.main identify sample.wav
```

### Full (diarization, CUDA, STT-ready)

```bash
sesatlas --config config/base.yaml \
  --set app.device=cuda \
  --set audio.channel_mode=auto \
  --set diarization.enabled=true \
  --set embedding.device=cuda \
  --set emotion.model=emotion2vec_plus_large --set emotion.device=cuda \
  diarize call.wav

sesatlas --config config/base.yaml \
  --set app.device=cuda --set audio.channel_mode=auto \
  --set diarization.enabled=true process call.wav
```

### ReDimNet2 Windows (CPU, numpy)

```bash
sesatlas --config config/base.yaml \
  --set app.device=cpu --set audio.channel_mode=auto \
  --set embedding.provider=redimnet2 --set embedding.model=b2 --set embedding.device=cpu \
  --set emotion.device=cpu --set search.backend=numpy --set benchmark.models=redimnet2_b2 \
  identify sample.wav
```

### SER Benchmark

```bash
sesatlas --config config/base.yaml \
  --set app.device=cpu \
  --set paths.database=data/database/ser-benchmark.db --set paths.index=data/indexes/ser-benchmark.faiss \
  --set audio.prefer_channel_separation=false --set vad.enabled=false \
  --set embedding.provider=fake --set embedding.model=deterministic --set embedding.device=cpu --set embedding.min_segment_seconds=0.1 \
  --set emotion.device=cpu --set emotion.min_speech_seconds=0.5 \
  --set search.enabled=false --set search.backend=numpy --set search.metric=cosine --set search.on_mismatch=rebuild \
  --set identification.enabled=false \
  --set enrollment.aggregation=centroid --set enrollment.min_total_speech_seconds=0.1 \
  --set benchmark.enabled=true --set benchmark.warmup_runs=1 --set benchmark.test_runs=1 --set benchmark.models=emotion2vec_plus_base \
  ser-benchmark --manifest data/manifests/ser.csv
```

### Docker (deployment profile, env relocation + hardening)

```bash
docker run --rm -p 8000:8000 -v "$PWD/models:/models" -v "$PWD/data:/data" sesatlas-poc
# inside image: SPEAKER_CONFIG=/app/config/application-docker.yaml (paths via SPEAKER_DATA_DIR/MODEL_DIR)
```

The container profile is hardened deliberately, unlike the local-first `base.yaml`:

- `api.auth_required: true` — every `/v1/*` request, except `/health`, `/ready`, `/docs`
  and `/openapi.json`, must carry `Authorization: Bearer $SESATLAS_API_TOKEN`. The browser
  UI (`/` and `/ui/*`) is exempt and relies on the network boundary. With the env var unset
  the server starts but answers 401 (fail closed).
- `api.rate_limit_requests: 100` per client per 60 s window — the limiter is
  off (`0`) in `base.yaml`; raise it for API-heavy consumers.

### GUI persistence

`POST /v1/config/save` → `.gui-local.json` (gitignored). Next `uvicorn` without `SPEAKER_CONFIG` loads `.gui-local.json` → `base.yaml`. To ignore UI state: `rm .gui-local.json` or
`SPEAKER_CONFIG=config/base.yaml uvicorn sa_app.api.app:app`.

## Makefile targets

```makefile
CONFIG ?= config/base.yaml
run: SPEAKER_CONFIG=$(CONFIG) python -m uvicorn sa_app.api.app:app --host 0.0.0.0 --port 8000
benchmark: python -m sa_app.cli.main --config $(CONFIG) benchmark --manifest data/manifests/test.example.csv
rebuild-index: python scripts/rebuild_index.py --config $(CONFIG)
# with overrides:
# make benchmark CONFIG="config/base.yaml --set search.backend=numpy"  # or split via EXTRA_ARGS
```

For complex overrides prefer a shell alias / `scripts/` wrapper:

```bash
# scripts/benchmark.sh
exec python -m sa_app.cli.main --config config/base.yaml \
  --set search.backend=numpy --set search.metric=cosine \
  benchmark --manifest data/manifests/test.example.csv "$@"
```

## `embedding.model` and provider snapshots

`embedding.model` now reaches **every** provider. Previously only ReDimNet2 consumed this value while CAM++ and ECAPA hard-coded their own snapshots, so a configured value was silently ignored. The
matching folder is the snapshot downloaded with `scripts/download_models.py`:

| Provider | `embedding.model` | Snapshot folder | `model_key` |
|---|---|---|---|
| `redimnet2` | `b2` (or another variant) | torch hub cache | `redimnet2_b2` |
| `campplus` | `3dspeaker_16k` (default) | `campplus/iic-speech_campplus_sv_zh-cn_16k-common` | `campplus_3dspeaker_16k` |
| `ecapa` | `speechbrain_voxceleb` (default) | `ecapa/speechbrain-spkrec-ecapa-voxceleb` | `ecapa_speechbrain_voxceleb` |

`config/base.yaml` and previously saved local settings may still carry `model: campplus_cn_common` or a raw snapshot folder name; both resolve to the **default variant** because they point at the same
model, so setup does not break. An unknown value is not silently ignored: it raises an error naming the valid values and the `python scripts/download_models.py <provider>` command.

Because `model_key` is derived from the variant name, two different snapshots cannot share the same key; saved profiles across users therefore stay valid.

## Enrollment profiling mode and sub-center settings

`enrollment.aggregation` takes three values (Pydantic + the `config/base.yaml` default is `multi_reference`, a select box on the Settings screen):

```yaml
enrollment:
  aggregation: sub_center        # centroid | multi_reference (default) | sub_center
  max_sub_centers: 3             # 1–8, per-speaker ceiling
  sub_center_split_threshold: 0.15  # cosine distance (0–1); splitting stops at the partition diameter
```

`aggregation=multi_reference` and `sub_center` store the reference embeddings; `centroid` keeps only the single speech-duration-weighted centroid. `sub_center` mode deterministically produces at most
`max_sub_centers` sub-centers from the active references and adds them to the search index. Mode changes are detected at service start: missing sub-centers are regenerated for sub_center
(`ensure_profile_sub_centers`), stored sub-centers are cleared on return to other modes, and the FAISS index is automatically rebuilt on a `profile_mode` mismatch. Invalid combinations (`centroid` +
out-of-range sub-center parameters) are rejected by Pydantic validation; API responses return the active `aggregation` and its parameters.

## Owner-anchored folder layout

A folder data source carries a `folderLayout` field (`flat` | `owner` | `gsm` | `auto`); the `owner` value treats every first-level folder as one owner whose recordings may also hold other parties.
Each recording is diarized, the persona voiceprints are clustered across the whole folder, and the cluster present in the most recordings is taken as the owner; the other clusters are reported as
skipped in the run warnings. Clusters are joined at `enrollment.owner_cluster_similarity` (default `0.5`); persona minimums and the persona cap reuse `registration_min_persona_speech_seconds` and
`registration_max_personas`. See [../engines/enrollment-and-persistence.md](../engines/enrollment-and-persistence.md#data-source-integration-folderlayout).

## Similarity threshold precedence

`identification.similarity_threshold` and `verification.similarity_threshold` (`config/base.yaml`, default 0.7) bind **only the cosine metric**. Every other metric reads its own profile instead:
`identification.metric_profiles.<metric>.similarity_threshold` and `verification.metric_profiles.<metric>.similarity_threshold`. The default `search.metric: hybrid` therefore uses
`metric_profiles.hybrid.similarity_threshold` (default 0.82), not the headline 0.7 — an operator tuning the headline knob sees no effect on the default pipeline. Tuning a non-cosine pipeline means
tuning (or threshold-calibrating) that metric's profile; `scripts/calibrate_threshold.py` writes the profile of the metric it measures. `min_top1_top2_margin` follows the same precedence.

Because the effective bar differs per metric, a raw similarity is not comparable across runs that used different metrics, and a score alone does not say whether a match was close to the bar.
Identification results therefore carry the applied threshold (`SpeakerResult.threshold`), and the analyze form names the metric a run will score with instead of offering an "automatic" choice that
would only resolve back to the same value.

A match at 0.84 therefore says nothing on its own: under cosine the bar is 0.7 and the match is clear, while under the default hybrid the bar is 0.82 and 0.84 clears it by 0.02. Confirm the metric and
threshold on the result before treating a score as a match.

## Frozen trees, the effective tree, and runtime changes

Every settings model inherits `StrictModel`, which is `frozen`: once validated, a configuration tree can never be written to. There is no in-place tuning of a running system — not in tests, not in the
engine factory, not in threshold calibration.

What can look like mutation is **adoption of the effective tree**. When the service tree is built, the speaker engine derives two things as new immutable trees:

- `search.duration_saturation_seconds` inherits the enrollment knob's value, so matching
  and enrollment agree on what "long enough" means (and the calibration fingerprint sees
  the effective value), and
- a matching calibration artifact (`search.calibration` path) overrides the per-metric
  similarity thresholds (see "Similarity threshold precedence" above for where each
  metric reads its bar).

`state.apply` — the admin settings and apply-configuration endpoints — validates a whole new tree, swaps it in atomically under the service lock, and adopts the replacement's effective tree as the
shared view, so `state.config` always shows what the runtime is actually running with. Old trees are retired when the last request lease on them ends.

Code that needs a variant (benchmark profiles, smoke runs, test fixtures) builds it with `overlay_config(base, section={"field": value, ...})` from `sa_app.config.assembly` — one level of per-section
overlays — or `model_copy(update=...)` for deeper rewrites. An assignment into a settings tree raises a `ValidationError` at runtime.

## Importing audio from outside the data sources

An operator can bring in a file they already have (a browser upload) or one behind a link, without first registering a folder for it. Both are **staged** under `paths.imports` (default
`data/imports`), which is registered as an ordinary folder data source. That is the design in one sentence: the inference executor only ever receives a filesystem path, and
`DataSourceRegistry.resolve_audio` only accepts a relative path inside a registered folder, so staging an import as a managed source makes it analysable, enrollable and re-runnable with **no new job
type and no retention token**.

```yaml
paths:
  imports: data/imports           # staging root, registered as a folder data source

api:
  import_enabled: true             # the import panel on the Analysis screen
  import_url_enabled: true         # fetching a URL: on by default, see below
  import_url_max_duration_seconds: 900.0
  import_url_timeout_seconds: 120.0
  import_retention_hours: 72.0     # 0 keeps every staged import
  import_requires_allowed_root: true

audio:
  transcoder: sndfile              # sndfile | ffmpeg
```

**An import is staged, not analysed.** The response (and the UI redirect) names the `sourceId` / `relativePath` pair the Analysis screen already accepts, so the operation, metric and speaker controls
stay the single path into a run and the run is recorded like any other. A rejected import re-renders the Analysis screen with a named error rather than dropping the operator somewhere else.

### `audio.transcoder` — why an import can need transcoding

The analysis path decodes with libsndfile alone, which covers WAV, FLAC, MP3 and OGG/Vorbis/Opus. It does **not** cover AAC-in-MP4 (`.m4a`, the iPhone default) or WebM. An import in one of those
containers is normalised **once, at import time**, to FLAC, so the hot analysis path stays dependency-free.

| `transcoder` | behaviour |
| --- | --- |
| `sndfile` (default) | No transcoding. A file libsndfile cannot read is refused with a message naming `audio.transcoder`. |
| `ffmpeg` | Transcodes through the `ffmpeg` binary, which must be on `PATH`. |

Selecting `ffmpeg` when the binary is absent raises `ModelUnavailableError` at the point of use, not at import time — the same convention as the VAD, diarization and search backends. Note this also
**fixes `.m4a`**, which has always been in `AUDIO_SUFFIXES` but is unreadable by libsndfile: with `transcoder: ffmpeg` such a file now works everywhere, not only on import.

### URL import is SSRF-screened and on by default

`api.import_url_enabled` is **true** by default: fetching a user-supplied URL is a server-side request on the operator's behalf, so it is screened before anything is fetched. Set it to **false** to
refuse URL imports entirely. `reject_private_url` accepts only `http`/`https`, resolves the host and refuses any address that is not globally routable — which blocks loopback, RFC1918 private ranges,
link-local, and cloud metadata endpoints such as `169.254.169.254`. A literal address is checked without a DNS lookup; a hostname is checked by its **resolved** address, so DNS rebinding does not
bypass it. Only a single item is ever fetched: `noplaylist` plus `playlist_items=1` in the downloader, and an explicit refusal of playlist/tab extractors, so a channel URL cannot fan out into an
unbounded import. Size and duration are capped by `api.max_upload_bytes` and `api.import_url_max_duration_seconds`, and the size limit is enforced from yt-dlp's progress hook so an oversized transfer
aborts mid-download rather than after the fact.

`url-import` is an optional extra (`pip install '.[url-import]'`); without it the endpoints return an actionable 503 naming both the extra and the setting to turn off.

## Duplicate speaker detection and merge settings

The thresholds of the "Find duplicates…" tool on the Library → Catalog tab live in the `speaker_management` section (Settings → Operations → Speaker management):

```yaml
speaker_management:
  dedup_enabled: true              # enable/disable duplicate detection
  duplicate_score_threshold: 0.95   # pairs above this are an auto-merge group (0–1)
  suggestion_score_threshold: 0.80  # between this and the duplicate threshold: manual suggestion (0–1)
  dedup_metric: auto               # deprecated, ignored: the scan always uses search.metric
  dedup_top_k: 20                  # nearest candidates scanned per person
```

`duplicate_score_threshold` must be at least `suggestion_score_threshold`. The scan uses the current search backend (hence the same `search.metric` scale); scores are raw similarities, not
probabilities while calibration is off.

`dedup_metric` is a deprecated no-op and is withheld from the settings form. The duplicate scan always scores with `search.metric`, because the two thresholds are single values rather than per-metric
profiles: scoring them on another metric's scale would compare `0.95` against the wrong score distribution. The key stays in the schema so saved configurations keep loading, and a load-time warning
names `search.metric` as the control to change instead.

## Decision records (config design)

- **External merge dependency — rejected:** the `deepmerge` proposal was not accepted. The
  single decisive rule for config merge is "merge mappings recursively, replace every other
  value including lists"; the local implementation is small, typed and cycle-tested, and the
  profile-specific policy the project still needs would add a runtime dependency without
  removing the invariants.
- **Removing public profile files — rejected:** existing profile paths are referenced in CLI
  examples, scripts, tests, Docker and user automation. Deleting them or moving to an
  implicit environment variable would be a breaking and less reproducible interface; the
  profiles are kept as small hierarchical overrides. The Turkish benchmark is not a separate
  profile file; it is a `--set` override set on top of `base.yaml` (see "Benchmark Turkish"
  above).
- **Profile directory move — deferred:** existing `config/application-*.yaml` names stay
  stable; their contents apply the recommended base-plus-overrides model. The next major
  release may move them under `profiles/` with a deprecation window; the directory layout
  alone does not currently justify breaking the documented paths.
- **Freezing the settings trees — accepted (0.116.8):** the composition root used to write
  derived values (calibrated thresholds, the search-stage saturation) into the shared
  config object in place, so every holder silently saw them. `StrictModel` is now frozen
  and the derivation happens as new immutable trees that `state.apply` adopts; an
  attempted assignment raises immediately instead of leaking between holders. The
  submitted tree, the effective tree, and operator saves (`.gui-local.json`) now have
  clearly separated lifecycles.

## Multi-job scheduling and intra-job CUDA parallelism

Concurrency and GPU batching are controlled through `api`, `enrollment`, `embedding`, and `emotion`:

```yaml
api:
  inference_workers: 4       # warm subprocess / thread pool workers (>=1)
  max_concurrent_jobs: 8     # maximum active shared one-shot jobs (>=1)
  max_writer_jobs: 4         # maximum concurrent catalog writer jobs (1–32)
  intra_job_workers: 4       # per-job parallel file/speaker workers (1–32)
enrollment:
  workers: 4                 # parallel speaker/file enrollment workers (1–32)
embedding:
  batch_size: 32             # length-bucketed GPU batch size across CAM++, ECAPA, ReDimNet2
  segment_aggregation: duration_weighted_centroid   # centroid | duration_weighted_centroid (default)
emotion:
  batch_size: 16             # Emotion2Vec window batch size
```

## Migration notes (1.0 breaking)

* `config/application.yaml`, `application-benchmark*.yaml`, `application-demo.yaml`,
  `application-full.yaml`, `application-redimnet2-windows.yaml`, `application-ser-benchmark.yaml`,
  `application-gui.yaml` removed. Replace with the override sets above.
* `.gitignore` now ignores `.gui-local.json` instead of `config/application-gui.yaml`.
* `SPEAKER_CONFIG` default is now `config/base.yaml` (plus `.gui-local.json` if present).
