# SesAtlas

A self-hosted speaker recognition and voice analysis platform for answering **who is speaking**.
SesAtlas supports Python 3.11 and 3.12. It extracts
speaker embeddings, enrolls speaker profiles, performs 1:1 verification and 1:N open-set
identification, optionally diarizes mono calls, and avoids diarization when stereo channels
already separate caller and agent.

This project does not perform transcription and does not call cloud inference APIs.

## Concepts

- **Verification (1:1):** Is this voice the claimed speaker?
- **Identification (1:N):** Which enrolled speaker is closest?
- **Open-set identification:** Return `UNKNOWN` if threshold or Top1/Top2 margin fails.
- **Diarization:** Produce temporary `SPEAKER_00` timelines. Identification maps those
  temporary labels to enrolled identities.

```mermaid
flowchart TD
  A["WAV input"] --> B["Load, validate and resample"]
  B --> C{"Stereo separation?"}
  C -->|Yes| D["Independent channel streams"]
  C -->|No| E["VAD and optional diarization"]
  D --> F["Segment embeddings"]
  E --> F
  F --> G["L2 normalized centroid"]
  G --> H["NumPy or FAISS cosine search"]
  H --> I["Threshold and margin decision"]
```

## Technical documentation

The Turkish module-by-module documentation starts at [`docs/README.md`](docs/README.md). It
covers audio/VAD, speaker characteristics and embeddings, multi-model fusion alternatives,
cosine similarity, search, identification/verification, diarization, enrollment/SQLite,
benchmark datasets, API/UI, and the revision/checksum inventory for large files excluded from
Git.

## Installation

Use Python 3.11. Large model files are not stored in Git.

```bash
python -m venv .venv
.venv/bin/python -m pip install -c constraints/py311.txt -e ".[full,dev]"
python scripts/download_models.py redimnet2 --revision <reviewed-commit>
```

On Windows PowerShell, activation is `.venv\Scripts\Activate.ps1`; use `python` for the same
commands. The lightweight demo profile uses a deterministic test embedder and needs no model:

```powershell
python -m pip install -e ".[dev]"
python -m uvicorn speaker_recognition.api.app:app --workers 1
```

Set `SPEAKER_CONFIG=config/application-demo.yaml` before starting the demo API. The fake model
exists for automated tests and wiring demonstrations; it is not a real speaker recognizer.

## Model setup

Each provider is lazy-imported. Install only the extras you use and run the downloader while
online:

```bash
python scripts/download_models.py redimnet2 --revision <commit-sha>
python scripts/download_models.py campplus --revision <modelscope-revision>
python scripts/download_models.py ecapa --revision <huggingface-revision>
python scripts/download_models.py diarization
```

`models/model-manifest.json` records resolved source revisions and every downloaded file hash.
ReDimNet2 uses the official local `torch.hub` entrypoint, CAM++ uses the official ModelScope
speaker-verification pipeline, and ECAPA uses SpeechBrain `EncoderClassifier`.

## Configuration

- `application.yaml`: ReDimNet2, VAD, FAISS, diarization off.
- `application-demo.yaml`: fake embedding, no VAD, NumPy; intended for tests/demo only.
- `application-full.yaml`: mono diarization plus identification; stereo still bypasses diarization.
- `application-benchmark.yaml`: repeatable model comparison profile.

Select a profile with global CLI `--config` or the `SPEAKER_CONFIG` environment variable. All
files are complete configurations and are strictly validated. Embeddings from different
`model_key` values or dimensions are never mixed.

Audio is converted to channel-first float32 in `[-1,1]` and resampled to 16 kHz. Resampling an
8 kHz telephone signal does **not** restore lost high-frequency content. Files over the maximum
duration are rejected by default; `over_duration_policy: truncate` is explicit.

## CLI

```bash
python -m speaker_recognition.cli.main --config config/application.yaml enroll \
  --speaker-id CUSTOMER_001 refs/a.wav refs/b.wav
python -m speaker_recognition.cli.main --config config/application.yaml identify test.wav
python -m speaker_recognition.cli.main --config config/application.yaml verify \
  --speaker-id CUSTOMER_001 test.wav
python -m speaker_recognition.cli.main --config config/application-full.yaml diarize call.wav
python -m speaker_recognition.cli.main --config config/application-full.yaml process call.wav
python -m speaker_recognition.cli.main --config config/application.yaml rebuild-index
```

The `embed` command requires an explicit output path:

```bash
python -m speaker_recognition.cli.main --config config/application.yaml embed voice.wav --output voice.npy
```

## REST API

Start one worker (the PoC uses a process-local lock):

```bash
SPEAKER_CONFIG=config/application.yaml python -m uvicorn \
  speaker_recognition.api.app:app --host 0.0.0.0 --port 8000 --workers 1
```

Web interface and endpoints:

- `GET /ui` provides the simple end-user screen for identify, enrollment, verification, and multi-speaker processing
- `GET /ui/settings` provides the configuration control panel with short descriptions for each setting
- `GET /health`, `GET /ready`, `GET /v1/speakers`
- `GET /v1/config`, `POST /v1/config/validate`, `/v1/config/apply`, `/v1/config/save`
- `POST /v1/enrollment`, `DELETE /v1/speakers/{speaker_id}`
- `POST /v1/embed`, `/v1/verify`, `/v1/identify`, `/v1/diarize`, `/v1/process`
- `POST /v1/index/rebuild`

Audio endpoints use multipart uploads. `/v1/embed` returns the raw vector only when both
`include_embedding=true` and `api.expose_embeddings=true`. Domain failures become stable 4xx/5xx
JSON responses; Python tracebacks are never returned.

Open `http://127.0.0.1:8000/` to use the configuration GUI. Every setting includes a short
description. **Validate** checks Pydantic constraints, **Apply** rebuilds and atomically swaps the
in-process services, and **Save YAML** writes `config/application-gui.yaml`. Applied settings are
in-memory until restart; start with `SPEAKER_CONFIG=config/application-gui.yaml` to reuse the saved
profile. Do not apply a new configuration while a long-running request is active; the PoC is
designed for a single process and one Uvicorn worker.

## Persistence and FAISS

SQLite is authoritative. Profiles include model key, dimension, normalization flag, reference
count and float32 centroid checksum. FAISS uses normalized vectors in `IndexFlatIP + IndexIDMap2`.
Its sidecar metadata includes model identity, dimension, vector count and SQLite catalog revision.
Startup either fails on inconsistency or explicitly rebuilds according to `search.on_mismatch`.

Changing embedding provider requires enrollment profiles generated by that provider. Rebuilding
an index cannot convert old vectors into a new model space.

## Benchmark and calibration

Test manifest:

```csv
speaker_id,path,split,is_known
CUSTOMER_001,data/test/001.wav,test,true
UNKNOWN_001,data/test/u001.wav,test,false
```

```bash
python -m speaker_recognition.cli.main --config config/application-benchmark.yaml benchmark \
  --enrollment-manifest data/manifests/enrollment.csv \
  --manifest data/manifests/test.csv --output reports/benchmark.json \
  --csv-output reports/benchmark.csv
python scripts/calibrate_threshold.py data/manifests/trials.csv --target-far 0.01
python -m speaker_recognition.cli.main --config config/application-benchmark.yaml benchmark \
  --manifest data/manifests/test.csv --scales 1,10,50,100,250,500,1000
python scripts/evaluate_der.py reference.rttm hypothesis.rttm
```

The benchmark reports Top-1, known recall, unknown rejection, false identification, latency
percentiles, wall time, throughput and RTF. The calibration manifest columns are
`left_path,right_path,is_same`; its report includes same/different distributions, EER, FAR and
FRR. A similarity score is not a probability, and the shipped `0.70` is only a demo threshold.

Create telephone variants with:

```bash
python scripts/make_telephone_variant.py clean.wav phone.wav --codec mulaw
```

## Tests and quality

```bash
python -m pytest -m "not integration"
python -m pytest -m integration
python -m ruff check .
```

Unit/default tests use fake providers and never download neural models. Real provider tests are
marked `integration` and skip when the model cache or optional runtime is absent.

## Docker

```bash
docker build -t speaker-recognition-poc .
docker run --rm -p 8000:8000 \
  -v "$PWD/models:/models" -v "$PWD/data:/data" speaker-recognition-poc
```

The image selects `config/application-docker.yaml`, whose model paths point under `/models` and
database/index/enrollment paths point under `/data`. Weights are not baked into the image.

## Privacy, security and limitations

Speaker embeddings are biometric-like sensitive data. Raw embeddings and audio are neither
logged nor returned by default, and enrollment audio is not stored. This PoC has no authentication
or encryption at rest and must not be exposed directly to an untrusted network.

It is a single-process CPU-oriented PoC: no distributed mutation lock, streaming inference,
cross-process FAISS coordination, transcription, overlap confidence model, approximate index or
production threshold claim is included. Accuracy and latency must be measured on representative
telephone audio before deployment.
