# SesAtlas

A self-hosted speaker recognition and voice analysis platform. Answers two questions from an audio file or a live call:

- **Who is speaking?**
- **How does the voice sound emotionally?**

It runs offline, in a single process, on CPU or GPU. No cloud dependency, no telemetry.

## What it does

- **Verification (1:1)** — is this voice the claimed speaker?
- **Identification (1:N)** — which enrolled speaker is closest, or `UNKNOWN`?
- **Open-set decision** — returns `UNKNOWN` when the threshold or the Top-1/Top-2 margin fails.
- **Diarization** — splits a mono call into temporary `SPEAKER_00…` timelines, then maps them to enrolled identities.
- **STT** — optional Turkish transcription, stored per run.
- **SER** — optional acoustic emotion classification, not text sentiment analysis.

## Pipeline

```mermaid
flowchart TD
  A["WAV input"] --> B["Load, validate, resample"]
  B --> C{"Stereo separation?"}
  C -->|Yes| D["Independent channel streams"]
  C -->|No| E["VAD and optional diarization"]
  D --> F["Segment embeddings"]
  E --> F
  F --> G["Window + recording embeddings"]
  G --> H["FAISS reference and centroid pool"]
  H --> I["Cosine / L2 / Hamming / hybrid rerank"]
  I --> J["Threshold and margin decision"]
```

## Quick start

Requires **Python 3.12**. Model weights are not stored in Git.

```bash
python -m venv .venv
.venv/bin/python scripts/install_project.py
```

On Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe scripts\install_project.py
```

The installer adds the `full` and `dev` dependency groups, configures Git hooks, and downloads the default CAM++ and Emotion2Vec+ Base snapshots (pinned revisions, SHA-256 verified). For upgrades and troubleshooting see [INSTALL.md](INSTALL.md).

Start the API:

```bash
SPEAKER_CONFIG=config/base.yaml \
  python -m uvicorn speaker_recognition.api.app:app \
  --host 127.0.0.1 --port 8000
```

For a weight-free demo run of the operator UI (`config/demo.yaml`, fake providers, no model downloads): `make run-demo`.

Or run the CLI directly:

```bash
speaker-recognition --config config/base.yaml identify sample.wav
speaker-recognition --config config/base.yaml verify --speaker-id CUSTOMER_001 sample.wav
speaker-recognition --config config/base.yaml enroll --speaker-id CUSTOMER_001 refs/voice.wav
```

## Configuration

Three YAML files ship with the project:

| File                                 | Role                                                                   |
| ------------------------------------ | ---------------------------------------------------------------------- |
| `config/base.yaml`                   | Complete schema and safe defaults. Single source of truth.             |
| `config/application-callcenter.yaml` | Tail-window analysis, energy-select downmix, diarization 2–6 speakers. |
| `config/application-docker.yaml`     | Container paths under `/data` and `/models`, CPU inference.            |
| `config/demo.yaml`                   | Deterministic fake providers (weight-free demos/tests) — `make run-demo`. |

Profiles are thin: they override only what differs from `base.yaml`. Anything can be changed at runtime with `--set`:

```bash
--set app.device=cpu --set diarization.enabled=true --set embedding.provider=redimnet2
```

Lists use commas (`--set search.metric=cosine,l2`). Custom files may declare `extends: base.yaml`. Deep-merge semantics are documented in [docs/architecture/configuration.md](docs/architecture/configuration.md).

Embeddings from different models or dimensions are never mixed. Switching provider requires re-enrollment; old vectors cannot be converted.

## CLI

Common commands (all accept `--config config/base.yaml`):

| Command                                            | Purpose                                                       |
| -------------------------------------------------- | ------------------------------------------------------------- |
| `enroll --speaker-id ID refs/*.wav`                | Enroll a speaker from reference audio.                        |
| `enroll-batch --directory DIR` or `--manifest CSV` | Bulk enrollment, one directory per speaker or a CSV manifest. |
| `identify FILE`                                    | 1:N open-set identification.                                  |
| `verify --speaker-id ID FILE`                      | 1:1 verification.                                             |
| `diarize FILE`                                     | Speaker timelines without identification.                     |
| `process FILE`                                     | Diarization plus identification.                              |
| `emotion FILE`                                     | Acoustic emotion classification.                              |
| `embed FILE --output out.npy`                      | Raw embedding vector.                                         |
| `rebuild-index`                                    | Rebuild FAISS indexes from SQLite profiles.                   |
| `benchmark --manifest CSV`                         | Run a test manifest and write a report.                       |

## REST API

- `GET /ui/workspace` — source → registration → analysis operator workspace.
- `GET /ui/admin/settings` — runtime settings and system status pages.
- `POST /v1/{enroll,embed,verify,identify,diarize,process,emotion}` — multipart audio.
- `GET /health`, `/ready`, `/v1/speakers`, `/v1/config`, `/v1/benchmarks`.
- `POST /v1/config/{validate,apply,save}`, `POST /v1/index/rebuild`.
- `WS /v1/stream` — live 8 kHz PCM16LE stereo, one speaker per channel.

The API is **single-worker only** (process-local lock) and native thread budgets are auto-detected from the container, so no `--workers`/thread argument is needed — Uvicorn runs one process by default. See [docs/README.md](docs/README.md) for the full reference.

## Docker

```bash
docker build -t sesatlas .
docker run --rm -p 8000:8000 \
  -v "$PWD/models:/models" -v "$PWD/data:/data" sesatlas
```

The image selects `config/application-docker.yaml`. Weights are not baked in by default — mount `/models`. For an offline image:

```bash
docker build --build-arg INSTALL_MODELS=true -t sesatlas:with-models .
```

A `/models` bind mount hides baked weights; omit it when running the self-contained image.

## Models

Defaults: **CAM++** for embeddings, **Emotion2Vec+ Base** for emotion.
Optional: ReDimNet2-B2, SpeechBrain ECAPA, Emotion2Vec+ Large, sherpa-onnx diarization, faster-whisper STT.

```bash
python scripts/download_models.py redimnet2   # one provider
python scripts/download_models.py all         # every supported model
python scripts/download_models.py --list-revisions
```

Revisions are pinned to immutable commits and verified on subsequent runs.
`models/model-manifest.json` records every resolved revision and file hash.

## Tests and quality

```bash
python -m pytest tests/unit
python -m pytest tests/integration
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

Unit tests use fake providers and download nothing. Real-provider tests are marked `integration` and skip when the model cache is absent.

## Versioning

`MAJOR.MINOR.PATCH`. Use the automated command; do not edit version files by hand.

```bash
make version-bump BUMP=patch TYPE=fix \
  DESCRIPTION="correct threshold selection" \
  DETAILS="Use the metric-specific calibrated threshold in verification."
```

SesAtlas is in active development with **no 1.0 release yet**, so MAJOR stays `0`: breaking
changes bump MINOR (pre-1.0), features bump MINOR, fixes bump PATCH. A `1.0.0` release can
only be set on explicit owner approval by running the bump with `SESATLAS_APPROVE_MAJOR=1`;
`scripts/bump_version.py` refuses a `major` bump without it. Pull requests targeting `main`
must include a version greater than `main`'s current version.

## Privacy

Speaker embeddings are biometric-like data. Raw audio and vectors are neither logged nor returned by default; enrollment audio is not stored. This is a single-process PoC with **no authentication, no encryption at rest, and no rate limiting**. Do not expose it directly to an untrusted network — put it behind a reverse proxy or private boundary.

## Documentation

- [docs/README.md](docs/README.md) — module-by-module reference (Turkish).
- [INSTALL.md](INSTALL.md) — fresh install and in-place upgrade.
- [docs/architecture/configuration.md](docs/architecture/configuration.md) — profile and override semantics.
- [docs/engines/speech-to-text.md](docs/engines/speech-to-text.md) — STT setup and output layout.
- [docs/engines/speech-emotion-recognition.md](docs/engines/speech-emotion-recognition.md) — SER providers and CREMA-D smoke set.
