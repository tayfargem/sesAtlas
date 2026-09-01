# SesAtlas

A self-hosted speaker recognition and voice analysis platform for answering **who is speaking**
and estimating **how the speech sounds emotionally**.
SesAtlas supports Python 3.11 and 3.12. It extracts
speaker embeddings, enrolls speaker profiles, performs 1:1 verification and 1:N open-set
identification, optionally diarizes mono calls, and avoids diarization when stereo channels
already separate caller and agent.

The optional, local STT module transcribes Turkish audio with a selectable open-source model;
it does not call cloud inference APIs. The optional SER module performs acoustic emotion
classification, not text sentiment analysis.

## Concepts

- **Verification (1:1):** Is this voice the claimed speaker?
- **Identification (1:N):** Which enrolled speaker is closest?
- **Open-set identification:** Return `UNKNOWN` if threshold or Top1/Top2 margin fails.
- **Diarization:** Produce temporary `SPEAKER_00` timelines. Identification maps those
  temporary labels to enrolled identities.
- **STT:** Optionally turn Turkish speech into timestamped text and persist run artifacts.

```mermaid
flowchart TD
  A["WAV input"] --> B["Load, validate and resample"]
  B --> C{"Stereo separation?"}
  C -->|Yes| D["Independent channel streams"]
  C -->|No| E["VAD and optional diarization"]
  D --> F["Segment embeddings"]
  E --> F
  F --> G["Window + recording embeddings"]
  G --> H["FAISS reference and centroid candidate pool"]
  H --> I["Cosine/L2/Hamming/hybrid rerank"]
  I --> J["Threshold and margin decision"]
```

## Technical documentation

The Turkish module-by-module documentation starts at [`docs/README.md`](docs/README.md). It
covers audio/VAD, speaker characteristics and embeddings, multi-model fusion alternatives,
cosine similarity, search, identification/verification, diarization, enrollment/SQLite,
benchmark datasets, API/UI, and the revision/checksum inventory for large files excluded from
Git.

## Installation

Use Python 3.11 or 3.12. Large model files are not stored in Git.

For short fresh-install and existing-repository upgrade steps, see
[`INSTALL.md`](INSTALL.md).

```bash
python -m venv .venv
.venv/bin/python scripts/install_project.py
```

On Windows PowerShell the equivalent bootstrap command is:

```powershell
.\.venv\Scripts\python.exe scripts\install_project.py
```

The installer adds the `full,dev` dependency groups, configures repository hooks and downloads
the default CAM++ and Emotion2Vec+ Base snapshots. Downloads use immutable revisions and are
SHA-256 verified on subsequent installer runs. `make install` runs the same bootstrap flow.

The lightweight demo profile uses a deterministic test embedder and needs no model:

```powershell
python scripts/install_project.py --models none
python -m uvicorn speaker_recognition.api.app:app --workers 1
```

Set `SPEAKER_CONFIG=config/base.yaml` plus demo overrides (see `docs/configuration-profiles.md`
`--set embedding.provider=fake --set vad.enabled=false`) before starting the demo API. The fake model
exists for automated tests and wiring demonstrations; it is not a real speaker recognizer.

## Model setup

Each provider is lazy-imported. A normal installation prepares the default speaker-recognition
and SER models:

```bash
python scripts/install_project.py
```

Use `--without-dev` for a runtime-only environment, `--models ser` for both Emotion2Vec+ sizes,
or `--models all` for every supported model. A comma-separated list is also accepted:

```bash
python scripts/install_project.py --without-dev --models ser
python scripts/install_project.py --skip-dependencies --models redimnet2,emotion2vec_plus_base
```

`--models none` skips weights. The lower-level `download_models.py` commands remain available for
preparing one provider at a time.

The downloader pins these reviewed, immutable revisions automatically:

| Runtime role | Provider/model | Default revision |
|---|---|---|
| Default embedding | CAM++ (`iic/speech_campplus_sv_zh-cn_16k-common`) | `a045b2afcaa9c3049c98a9215a2bc274407ab237` |
| Optional embedding | ReDimNet2-B2 (`PalabraAI/redimnet2`) | `cdc875670034dd7068013ca2ab21ec083a040ff8` |
| Optional embedding | SpeechBrain ECAPA (`speechbrain/spkrec-ecapa-voxceleb`) | `0f99f2d0ebe89ac095bcc5903c4dd8f72b367286` |
| Optional diarization | sherpa-onnx release assets | `official-release-assets` |
| Default acoustic emotion | Emotion2Vec+ Base | `ff826f296ee8d43eccf03f955defdde668c21648` |
| Optional acoustic emotion | Emotion2Vec+ Large | `6b7a78bba3268a48d87d3d8ebb99f68a93c41d6b` |

Download an optional provider with its reviewed default, or download everything:

```bash
python scripts/download_models.py redimnet2
python scripts/download_models.py ecapa
python scripts/download_models.py diarization
python scripts/download_models.py ser
python scripts/download_models.py all
```

Run `python scripts/download_models.py --list-revisions` to print the defaults. To test a
different immutable snapshot for one repository provider, pass
`--revision <commit-or-revision>`; moving names such as `main` and `master` are rejected.

`models/model-manifest.json` records resolved source revisions and every downloaded file hash.
ReDimNet2 uses the official local `torch.hub` entrypoint, CAM++ uses the official ModelScope
speaker-verification pipeline, and ECAPA uses SpeechBrain `EncoderClassifier`.

## Configuration

Only two YAML files are shipped:

- `base.yaml`: complete shared schema (single source of truth, all validated keys).
- `application-docker.yaml`: Docker relocation via `${SPEAKER_DATA_DIR}` / `${SPEAKER_MODEL_DIR}`.

All former profiles are now one-line CLI override sets against `base.yaml` – zero duplication
(see `docs/configuration-profiles.md` and `Makefile` targets). Examples:

```bash
# identification (default)
speaker-recognition --config config/base.yaml identify sample.wav
# benchmark
speaker-recognition --config config/base.yaml --set app.mode=benchmark --set app.device=cpu \
  --set paths.database=data/database/benchmark.db --set embedding.provider=redimnet2 \
  --set search.backend=numpy --set search.metric=cosine benchmark --manifest data/manifests/test.csv
```

Both `--set key=value` and sugar `--key.subkey value` are supported; lists use comma-separated
`a,b,c`. Nested mappings are deep-merged via loader `_apply_overrides`; lists/scalars are replaced.
`extends: base.yaml` is still honoured for custom files, but the result is strictly validated via
Pydantic. Docker paths can be relocated with `SPEAKER_DATA_DIR` and `SPEAKER_MODEL_DIR`. GUI
“Save and apply” persists to `.gui-local.json` (gitignored) and is auto-preferred on next restart
unless `SPEAKER_CONFIG` is set. Embeddings from different `model_key` values or dimensions are never mixed.

`pyproject.toml` is the single source of truth for runtime and optional dependency ranges. The
bootstrap script installs the editable `full` (and normally `dev`) extras directly from it.

STT is disabled by default. Enable `stt.enabled`, select `stt.provider` and `stt.model` in the
settings page, and install the matching extra (`stt`, `stt-wav2vec`, or `stt-noisy`). Each run
writes `transcript.txt` and `result.json` below
`data/transcripts/YYYY-MM-DD/<time>-<run-id>/`; uploaded audio is not retained. See
[`docs/speech-to-text.md`](docs/speech-to-text.md).

The primary profile uses `embedding.device: auto`. At runtime this selects CUDA only when the
installed PyTorch build reports an available CUDA GPU; otherwise it safely uses CPU. Selecting
`cuda` explicitly is strict and returns a clear readiness error when the installed PyTorch build
is CPU-only. A CUDA-capable NVIDIA card alone is not sufficient: install the matching CUDA-enabled
PyTorch build in the same virtual environment.

Audio is converted to channel-first float32 in `[-1,1]` and resampled to 16 kHz. Resampling an
8 kHz telephone signal does **not** restore lost high-frequency content. Files over the maximum
duration are rejected by default; `over_duration_policy: truncate` is explicit.

## CLI

```bash
python -m speaker_recognition.cli.main --config config/base.yaml enroll \
  --speaker-id CUSTOMER_001 refs/voice.wav
python -m speaker_recognition.cli.main --config config/base.yaml identify test.wav
python -m speaker_recognition.cli.main --config config/base.yaml verify \
  --speaker-id CUSTOMER_001 test.wav
# full profile (diarization on)
python -m speaker_recognition.cli.main --config config/base.yaml --set app.mode=full --set app.device=cuda \
  --set diarization.enabled=true diarize call.wav
python -m speaker_recognition.cli.main --config config/base.yaml --set app.mode=full --set app.device=cuda \
  --set diarization.enabled=true process call.wav
python -m speaker_recognition.cli.main --config config/base.yaml emotion call.wav
python -m speaker_recognition.cli.main --config config/base.yaml rebuild-index
```

The `embed` command requires an explicit output path:

```bash
python -m speaker_recognition.cli.main --config config/base.yaml embed voice.wav --output voice.npy
```

### Bulk enrollment

Bulk enrollment accepts either one directory per speaker or a CSV manifest. Directory layout:

```text
data/bulk-enrollment/
├── CUSTOMER_001/
│   ├── reference-1.wav
│   └── reference-2.wav
└── CUSTOMER_002/
    └── reference.wav
```

```bash
python -m speaker_recognition.cli.main --config config/base.yaml enroll-batch \
  --directory data/bulk-enrollment --output reports/enrollment-batch.json
```

CSV columns are `speaker_id,path,display_name`; `display_name` is optional and relative audio
paths are resolved from the manifest directory. A ready-to-copy template is available at
`data/manifests/batch-enrollment.example.csv`:

```csv
speaker_id,path,display_name
CUSTOMER_001,audio/customer-001-a.wav,Example Speaker
CUSTOMER_001,audio/customer-001-b.wav,Example Speaker
CUSTOMER_002,audio/customer-002.wav,Example Speaker
```

```bash
python -m speaker_recognition.cli.main --config config/base.yaml enroll-batch \
  --manifest data/bulk-enrollment.csv --output reports/enrollment-batch.json
```

Each speaker is validated against the configured total speech-duration range. Expected audio or
duration failures are reported per speaker while the remaining speakers continue. The command
returns exit code `0` when every speaker is enrolled and `2` for a partial or fully failed batch.
The same workflow is available in the web UI through the **Toplu Kayıt** mode. Browser uploads
remain inside an isolated temporary directory; CSV paths must refer to files inside the selected
audio directory.

## REST API

Start one worker (the PoC uses a process-local lock):

```bash
SPEAKER_CONFIG=config/base.yaml python -m uvicorn \
  speaker_recognition.api.app:app --host 0.0.0.0 --port 8000 --workers 1
```

Web interface and endpoints:

- `GET /ui` provides the simple end-user screen for identify, enrollment, verification, and multi-speaker processing
- `GET /ui/settings` provides the configuration control panel with short descriptions for each setting
- `GET /health`, `GET /ready`, `GET /v1/speakers`
- `GET /v1/config`, `POST /v1/config/validate`, `/v1/config/apply`, `/v1/config/save`
- `POST /v1/enrollment`, `DELETE /v1/speakers/{speaker_id}`
- `POST /v1/embed`, `/v1/verify`, `/v1/identify`, `/v1/diarize`, `/v1/process`, `/v1/emotion`
- `WS /v1/stream` (8 kHz, PCM16LE, stereo telefon akışı; kanal başına bir konuşmacı)
- `WS /v1/stream?emotion=true` (10 sn pencere / 5 sn adımlı kanal bazlı duygu olayları)
- `GET /v1/benchmarks`
- `POST /v1/index/rebuild`

The identify view evaluates Hybrid, Cosine, L2, and Hamming from one shared query embedding and
shows the nearest candidate for UNKNOWN decisions. All UI pages inherit the browser/OS theme by
default and persist an explicit light/dark selection locally.

Audio endpoints use multipart uploads. `/v1/embed` returns the raw vector only when both
`include_embedding=true` and `api.expose_embeddings=true`. Domain failures become stable 4xx/5xx
JSON responses; Python tracebacks are never returned.

Enrollment does not require a fixed number of reference files. One or more files are accepted
when their combined VAD-detected speech duration is between 20 seconds and 5 minutes. The limit
applies to total usable speech, not to the number of uploaded files.

Open `http://127.0.0.1:8000/` to use the configuration GUI. Every setting includes a short
description. **Validate** checks Pydantic constraints, **Apply** rebuilds and atomically swaps the
in-process services, and **Save and apply** writes `.gui-local.json` (gitignored). This persisted
file is automatically preferred on the next startup (unless `SPEAKER_CONFIG` is set). Settings are
active immediately and survive restart. Do not apply a new configuration while a long-running
request is active; the PoC is
designed for a single process and one Uvicorn worker.

`/ui/architecture` shows the active pipeline, per-stage input/output contracts and estimated
compute intensity. Optional stages can be enabled or disabled from the diagram. `/ui/dashboard`
lists benchmark datasets, runs threshold/metric experiments (including an isolated built-in smoke
baseline), and visualizes persistent history. `/ui/data` manages local folder and SQLite data-source
statistics without deleting the underlying files.

For live calls, connect to `ws://127.0.0.1:8000/v1/stream`, send interleaved 8 kHz signed 16-bit
little-endian stereo frames, then send `{"type":"process"}`. Channel 0 and channel 1 are preserved
as independent speaker streams. `reset` clears the buffer and `close` ends the session.

When **Apply** changes the embedding provider/model, a FAISS file belonging to the previous model
is rebuilt from SQLite profiles compatible with the newly selected model. Old embeddings are never
converted or mixed. If no compatible profile exists, the new model still becomes active with an
empty index and the UI explicitly asks for enrollment with that model.

## Persistence and FAISS

SQLite is authoritative. Every `(speaker, model, audio hash, channel)` reference is stored
independently; quality/diversity selection activates at most 32 references per speaker and derives
a quality-weighted centroid. FAISS keeps exact normalized `IndexFlatIP` indexes for references and
speaker centroids plus 256-bit `IndexBinaryFlat` sidecars for Hamming candidate generation. The
candidate pool is reranked against all active references of each selected speaker. Metadata binds
model identity, SimHash settings, vector counts and the SQLite catalog revision.

Changing embedding provider requires enrollment profiles generated by that provider. Rebuilding
an index cannot convert old vectors into a new model space.

Batch telephone enrollment accepts an explicit `channel_index`, a fixed channel selection, or a
separate `recording_id + channel_index -> speaker_id` mapping CSV. Repeated audio is deduplicated by
hash and batch imports rebuild the indexes once at completion.

## Benchmark and calibration

Test manifest:

```csv
speaker_id,path,split,is_known
CUSTOMER_001,data/test/001.wav,test,true
UNKNOWN_001,data/test/u001.wav,test,false
```

```bash
# benchmark profile overrides against base.yaml
python -m speaker_recognition.cli.main --config config/base.yaml \
  --set app.mode=benchmark --set app.device=cpu --set embedding.provider=redimnet2 \
  --set search.backend=numpy --set search.metric=cosine benchmark \
  --enrollment-manifest data/manifests/enrollment.csv \
  --manifest data/manifests/test.csv --output reports/benchmark.json \
  --csv-output reports/benchmark.csv
python scripts/calibrate_threshold.py data/manifests/trials.csv --target-far 0.01
python -m speaker_recognition.cli.main --config config/base.yaml \
  --set app.mode=benchmark --set app.device=cpu --set embedding.provider=redimnet2 \
  --set search.backend=numpy --set search.metric=cosine benchmark \
  --manifest data/manifests/test.csv --scales 1,10,50,100,250,500,1000
python scripts/evaluate_der.py reference.rttm hypothesis.rttm
```

The benchmark reports Top-1, known recall, unknown rejection, false identification, latency
percentiles, wall time, throughput and RTF. The calibration manifest columns are
`left_path,right_path,is_same`; its report includes same/different distributions, EER, FAR and
FRR. A similarity score is not a probability, and the shipped `0.70` is only a demo threshold.
Each benchmark also writes an atomic JSON history record under
`benchmark.history_directory` (default `reports/benchmark-history`) with manifest hashes and row
counts, the complete effective configuration, timestamps and metrics.

Create telephone variants with:

```bash
python scripts/make_telephone_variant.py clean.wav phone.wav --codec mulaw
```

## Tests and quality

```bash
python -m pytest tests/unit
python -m pytest tests/integration
python -m ruff check .
python -m mypy
```

Unit/default tests use fake providers and never download neural models. Real provider tests are
marked `integration` and skip when the model cache or optional runtime is absent.

## Versioning

SesAtlas uses `MAJOR.MINOR.PATCH` semantic versions. Use the automated command instead of editing
the synchronized project/package version files manually. It validates the commit type and creates
a subject plus explanatory body:

```bash
make version-bump BUMP=patch TYPE=fix \
  DESCRIPTION="correct threshold selection" \
  DETAILS="Use the metric-specific calibrated threshold in verification."
```

Use `major` for incompatible changes, `minor` for backward-compatible features, and `patch` for
backward-compatible fixes. Types are `release` for major, `feat` for minor, and
`fix`/`docs`/`test`/`maint` for patch. Pull requests targeting `main` must contain a version greater
than the version currently on `main`.

## Docker

```bash
docker build -t speaker-recognition-poc .
docker run --rm -p 8000:8000 \
  -v "$PWD/models:/models" -v "$PWD/data:/data" speaker-recognition-poc
```

The image selects `config/application-docker.yaml`, whose model paths point under `/models` and
database/index/enrollment paths point under `/data`. By default weights are not baked into the
image; mount a model directory as above. For a self-contained/offline image, explicitly prepare
the Docker profile's ReDimNet2 and Emotion2Vec+ Base snapshots during the build:

```bash
docker build --build-arg INSTALL_MODELS=true -t speaker-recognition-poc:with-models .
# or: make docker-build INSTALL_MODELS=true
```

The opt-in image is substantially larger. A bind mount at `/models` hides baked weights, so omit
the model bind mount when running that image.

## Privacy, security and limitations

Speaker embeddings are biometric-like sensitive data. Raw embeddings and audio are neither
logged nor returned by default, and enrollment audio is not stored. This PoC has no built-in
authentication or encryption at rest and must not be exposed directly to an untrusted network.
Local path selection is disabled by default, and registered data sources are restricted to
`api.allowed_data_roots` (the default is `data/`). Configure additional trusted roots explicitly;
use a reverse proxy or private network boundary for authentication and rate limiting.

It is a single-process CPU-oriented PoC: no distributed mutation lock, incremental chunk-level inference,
cross-process FAISS coordination, always-on transcription, overlap confidence model, approximate index or
production threshold claim is included. Accuracy and latency must be measured on representative
telephone audio before deployment.

Prepare the fixed CREMA-D clean/A-law/mu-law smoke set with
`python scripts/download_ser_samples.py`; see
[`docs/speech-emotion-recognition.md`](docs/speech-emotion-recognition.md).
