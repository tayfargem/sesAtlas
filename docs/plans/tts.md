# Antalia 1 TTS Integration Plan

Date: 2026-09-25  
Status: planning complete; implementation has not started  
Selected approach: full TTS feature with an isolated Python 3.12 runtime

**Paths:** written before the engine split, when everything lived under
`src/speaker_recognition/`. The engine split has since landed, so the paths below are
recorded as the current ones: the engine package is `src/sa_tts/` (already created, holding
only `TTSConfig`), the host layer is `src/sa_app/`, the version marker is
`src/sa_app/__init__.py`, and there is no `speaker_recognition` package any more. Where this
plan says `src/speaker_recognition/tts/`, read `src/sa_tts/`.

## 1. Goal and success check

Add `cloud0day3/antalia-1` as an optional Turkish text-to-speech backend with a complete user-facing path:

1. typed configuration;
2. offline, revision-pinned model/runtime setup;
3. lazy and crash-isolated synthesis;
4. persistent WAV and JSON artifacts;
5. `POST /v1/synthesize`;
6. web UI and settings integration;
7. health/status reporting;
8. tests, licensing notices, and operational documentation.

The task is complete only when all of these are observed:

- SesAtlas still imports and runs on Python 3.11 without Antalia, Torch, BigVGAN, or the TTS runtime installed.
- `pip install -e ".[full]"` remains Python 3.11-compatible and does not install the isolated TTS environment.
- A short real Antalia request produces a non-empty 24 kHz mono WAV through the isolated runtime.
- The API returns the WAV metadata plus a short-lived playback token.
- The UI labels every result as synthetic speech, displays the required Antalia attribution, and can play the result.
- Unit tests, lint, typing, relevant integration/UI tests, and the project quality gate pass.
- No weights, virtual environments, generated speech, or other large/private artifacts are committed.

## 2. Verified upstream facts and immutable pins

Antalia 1 is not a `transformers` pipeline. It is a custom CrossFlow acoustic model and requires Antalia's inference code plus NVIDIA BigVGAN v2.

Use these reviewed pins rather than moving branches:

| Component | Source | Revision/pin |
|---|---|---|
| Antalia model | `cloud0day3/antalia-1` | `eaec2aad2da8c0db5fc359734470874dae82c603` |
| Antalia model weights SHA-256 | `model.safetensors` | `853a117ef95fa44efff785a6b674f380878da57879cb879d6d099d1e1444266e` |
| Antalia inference code | `0daycloud/antalia` | `20f9bfeaaefefb3ef723c292fe2bb0306e08823d` |
| BigVGAN weights | `nvidia/bigvgan_v2_24khz_100band_256x` | `c329ede9e9bbc100ddf5c91e2330a61921262370` |
| BigVGAN code | `NVIDIA/BigVGAN` | `7d2b454564a6c7d014227f635b7423881f14bdac` |
| BigVGAN compatibility change | Antalia's one-line Hub signature patch | apply idempotently and verify the expected old/new source text |

Runtime characteristics:

- Python 3.12 only for the Antalia environment; SesAtlas remains supported on Python 3.11 and 3.12.
- CUDA is recommended; CPU works but is slow.
- Output is 24 kHz mono WAV.
- Turkish-only, one fixed consented voice; no zero-shot cloning or speaker selection.
- The release recipe uses 32 Euler steps, seed `20260803`, the fixed `voicedata-candidate-b` speaker, the recipe's prosody vector, 120-character chunking, and the model-specific guidance values.
- The model is approximately 1.22 GB; BigVGAN also requires a large generator checkpoint.
- Long inputs and normalization-heavy text have elevated error rates.
- Upstream development is discontinued, so revisions must remain pinned and upgrades must be explicit.
- Model weights are licensed under Antalia OpenRAIL-M, not Apache-2.0. The code is Apache-2.0 and BigVGAN is MIT.

## 3. Architecture decision

### Parent process

The SesAtlas API process will:

- validate typed TTS configuration and local artifact paths;
- create a small `SynthesisService`;
- reject empty/overlong text before starting model code;
- allow only one synthesis process at a time to avoid loading multiple ~1.2 GB models concurrently;
- launch the configured Python 3.12 executable with a JSON request and a controlled environment;
- enforce a timeout, capture only a bounded stderr tail, and map success/error/crash/timeout to typed exceptions;
- atomically publish the generated WAV and JSON metadata;
- retain a copy in the existing bounded `PlaybackStore` for UI playback.

The parent must never import `torch`, `turkish_tts`, or `bigvgan`.

### Isolated child

A small `sa_tts.worker` module will run under the dedicated Python 3.12 environment. It will:

- read a versioned JSON request and write a versioned JSON outcome;
- import `synthesize_crossflow` only inside the child, after validating protocol/version/path inputs;
- load `inference-recipe.json` and pass its champion values rather than duplicating them in application code;
- set `PYTHONPATH` only to the pinned SesAtlas source, Antalia source, and patched BigVGAN source;
- write to a parent-supplied temporary WAV path;
- return sample rate, duration, normalized text, model, seed, steps, and other report fields;
- never download weights or read API configuration during synthesis.

Use one supervised child per request for the first version. This intentionally accepts a cold-start cost in exchange for simple crash isolation and no long-lived native worker protocol. A persistent model server, streaming, and batch synthesis are non-goals for this task.

## 4. Typed configuration contract

Add a `TTSConfig` beside `STTConfig` and a `tts` field on `ApplicationConfig`. Proposed fields:

| Field | Default | Purpose |
|---|---|---|
| `enabled` | `false` | Keeps all TTS code and artifacts optional. |
| `provider` | `antalia` | Literal provider for this release. |
| `model` | `cloud0day3/antalia-1` | User-selectable model identity, validated against the reviewed catalog. |
| `model_revision` | `eaec...` | Immutable Hugging Face model revision. |
| `vocoder_model` | `nvidia/bigvgan_v2_24khz_100band_256x` | Reviewed BigVGAN model identity. |
| `vocoder_revision` | `c329...` | Immutable Hugging Face vocoder revision. |
| `runtime_directory` | `.venv-tts` | Dedicated Python environment; resolve `bin/python` or `Scripts/python.exe` by platform. |
| `device` | `auto` | Resolve CUDA availability inside the child, never in the API process. |
| `output_directory` | `data/speech` | Persistent per-run WAV and JSON artifacts. |
| `max_characters` | `2000` | Conservative request limit; long synthesis remains explicitly chunked. |
| `timeout_seconds` | `900` | Wall-clock budget for one cold-start synthesis. |

Validation requirements:

- reject an empty text request and control characters;
- reject text over `tts.max_characters`;
- reject a configured output path that resolves to a file rather than a directory;
- reject manifest/revision/path mismatches when TTS is enabled;
- do not allow arbitrary speaker IDs, reference audio, model paths, recipe values, or filesystem paths through the public API.

Ship `tts.enabled: false` in `config/base.yaml`; profiles inherit it. `/v1/config` should expose the typed block automatically.

## 5. Domain and service design

Create a `src/sa_tts/` implementation package mirroring the existing `sa_stt` boundaries without importing STT types:

- `base.py`: `SynthesisResult`, `TurkishTTSEngine`, and the synthesis contract;
- `factory.py`: disabled/provider checks and lazy engine construction;
- `engines.py`: Antalia subprocess adapter, recipe validation, process supervision, timeout/crash mapping;
- `service.py`: input policy, single-flight guard, run directory creation, atomic artifact publication, metadata;
- `worker.py`: external-runtime-only JSON protocol and pinned Antalia call;
- `__init__.py`: narrow public exports.

Artifact layout:

```text
data/speech/YYYY-MM-DD/HHMMSS-<run-id>/
├── speech.wav
└── result.json
```

`result.json` must include:

- original and normalized text;
- fixed model and immutable model revision;
- vocoder identity/revision;
- Antalia recipe version;
- sample rate, channel count, duration, elapsed time, seed, and steps;
- `audio_kind: "synthetic_speech"`;
- `synthetic: true`;
- model/code attribution and source URLs;
- the upstream Antalia report without local secret/environment data.

Write `speech.wav.tmp`, validate that it is a readable non-empty WAV, then atomically rename it. Remove incomplete run directories on child failure.

## 6. Runtime installation and model download

### Runtime installer

Add an explicit `scripts/install_tts_runtime.py`; do not silently create a second environment from the normal installer.

The script should:

1. require a Python 3.12 interpreter;
2. create/reuse `.venv-tts` idempotently;
3. clone Antalia and BigVGAN under the ignored model/runtime area at the pinned commits;
4. apply the BigVGAN Hub compatibility change idempotently, failing if the upstream source no longer matches;
5. install the verified inference dependencies into that environment;
6. write a runtime manifest containing Python version, source commits, and resolved package versions;
7. run import/version smoke checks and print actionable remediation on failure.

Before finalizing dependency constraints, execute a compatibility spike with one short real synthesis. Pin the proven direct PyTorch/torchaudio and inference dependency versions in the setup script or a dedicated requirements file. Do not claim compatibility based only on imports.

### Model downloader

Extend `scripts/model_catalog.py` and `scripts/download_models.py`:

- add an `antalia` provider pinned to `eaec...`;
- add a `bigvgan` provider pinned to `c329...`;
- add a `tts` install group containing both;
- keep the default model group unchanged;
- let `all` include both because it explicitly means every supported artifact;
- use allow-lists so Antalia downloads only required release files and BigVGAN does not fetch discriminator/optimizer checkpoints;
- record every downloaded file's SHA-256 in the existing `models/model-manifest.json` format;
- verify the Antalia `model.safetensors` hash against the release recipe;
- reuse `is_verified_install` so unchanged verified snapshots are not downloaded again.

No model or source download occurs during API startup or synthesis.

## 7. API integration

Add `POST /v1/synthesize` with a small validated JSON body:

```json
{
  "text": "Merhaba, ben Antalia."
}
```

Response shape:

```json
{
  "synthesis": {
    "model": "cloud0day3/antalia-1",
    "modelRevision": "eaec...",
    "sampleRate": 24000,
    "channels": 1,
    "durationSeconds": 2.4,
    "processingTimeSeconds": 18.7,
    "synthetic": true,
    "audioKind": "synthetic_speech"
  },
  "artifacts": {
    "audioPath": "...",
    "metadataPath": "..."
  },
  "attribution": {
    "name": "Antalia 1",
    "authors": ["Sezgin Saygili", "Emre Kaplaner", "Oncel Ozgul", "Fikri San Koktas (Patientdesk.ai)"],
    "source": "https://huggingface.co/cloud0day3/antalia-1"
  },
  "playbackToken": "..."
}
```

API behavior:

- reject blank/control-character/overlong text with 422 before spawning a process;
- return 409 while another TTS call is active;
- return 503 with an actionable message when the dedicated runtime/model artifacts are unavailable or the child crashes;
- return 504 on timeout and terminate the child;
- run the blocking service call in FastAPI's thread pool so the event loop is not blocked;
- retain the generated WAV in the existing TTL playback store;
- include the synthesis endpoint under existing `/v1` authentication, CORS, and rate-limit controls;
- add TTS model/device state to `/health` and the UI status payload;
- do not warm up the 1.2 GB model in `/ready`; validate configuration/artifacts without loading native code.

Add a `SynthesisError` hierarchy and central exception mappings. Do not route TTS through `api.analysis`, `api.inference_worker`, batch source analysis, or the audio upload allow-list because synthesis is text-to-audio rather than analysis of a selected audio source.

## 8. UI integration

Provide a standalone synthesis panel, not an audio-source mode, because TTS has text input and no speaker/file source.

Add a small reusable `ui/tts.py` fragment/script and include it in both current analysis surfaces:

- legacy workspace analysis tools;
- new `/ui/analyze` template.

Panel behavior:

- multiline labelled Turkish text area with live character count and the configured maximum;
- submit button and in-progress state that survives slow cold starts;
- JSON submission to `/v1/synthesize`;
- result audio player via `playbackToken`;
- model, duration, sample rate, processing time, and artifact path;
- prominent, non-color-only “Yapay üretilmiş ses” disclosure;
- visible Antalia 1 attribution/link required by the model license;
- accessible status/error announcement and keyboard-operable controls;
- no TTS panel/action when `tts.enabled` is false, while settings still explain prerequisites.

Add a “Metinden sese” group under the Models settings category for enablement, provider/model identity, runtime directory, device, output directory, maximum text length, and timeout. Include the Python 3.12/separate-environment requirement in the help text.

The current working tree contains in-progress UI/template work. Implementation must re-read and merge with those files rather than restoring or overwriting them.

## 9. Tests

### Unit tests

Add focused deterministic tests for:

- disabled factory behavior without importing optional packages;
- TTS defaults and invalid bounds;
- service text normalization/limits and control-character rejection;
- run-directory uniqueness, WAV publication, JSON metadata, and failed-run cleanup;
- single-flight/busy behavior;
- subprocess command/environment construction using a fake Python executable;
- recipe-to-command mapping, fixed speaker/prosody, and output/report parsing;
- timeout, signal/crash, malformed child JSON, missing runtime, missing model, and revision mismatch;
- importing the parent TTS package when Torch/Antalia/BigVGAN are unavailable;
- model catalog defaults and downloader allow-list/manifest behavior;
- installer argument validation and cross-platform runtime executable resolution without creating an environment in unit tests;
- API serializer and exception mapping;
- algorithm version registration.

### API and UI tests

Extend existing API tests with a stub synthesis engine to verify:

- successful JSON synthesis response and playback token;
- empty, control-character, and overlong text return 422;
- disabled/unavailable runtime returns 503;
- busy synthesis returns 409;
- timeout returns 504;
- health/config status reflects TTS;
- artifacts contain the synthetic disclosure and attribution.

Extend Playwright coverage to verify:

- settings fields render and apply;
- enabled TTS shows the text panel and disabled TTS does not;
- successful synthesis renders the player and disclosure;
- API errors are visible and keyboard accessible;
- narrow viewport does not introduce horizontal overflow.

### Opt-in real integration test

Add `tests/integration/test_tts_antalia.py`, skipped unless both conditions hold:

- `SESATLAS_RUN_TTS_INTEGRATION=1`;
- the pinned runtime and model manifests exist.

Synthesize a short known Turkish phrase and assert:

- child exit success;
- readable mono 24 kHz WAV;
- non-zero duration;
- report model/revision match;
- synthetic/attribution metadata exists;
- no model files were written into the repository tree outside ignored model/runtime directories.

## 10. Documentation and licensing

Add `docs/engines/speech-to-text.md` and update relevant existing docs:

- `README.md` and `INSTALL.md`: explicit two-environment setup and commands;
- `docs/architecture/architecture.md`: new optional TTS adapter/worker boundary;
- `docs/interface/api-and-ui.md`: request/response/config contract;
- `docs/operations/known-limitations.md`: Turkish-only, fixed voice, no cloning/streaming, cold starts, long-input degradation, CPU cost, discontinued upstream development;
- `docs/operations/artifacts.md`: generated speech retention and cleanup;
- `THIRD_PARTY_LICENSES.md`: Antalia code/model, BigVGAN code/weights, exact source links, and license distinction;
- `config/base.yaml`: disabled full-schema defaults;
- `.gitignore`: `data/speech/` and any generated runtime-manifest paths;
- `CHANGELOG.md`: feature summary and operational prerequisites;
- `src/sa_app/versions.py`: synthesis contract version.

Documentation must state that operators remain responsible for complying with Antalia's use-based restrictions. The UI and artifacts must not present output as a human recording; impersonation, fraud/scams, unsolicited calls, and undisclosed deceptive use are prohibited by the model license.

## 11. Implementation order

1. Re-run repository status/log/version checks and re-read all overlapping modified files.
2. Add the exact task from the Deferred TODO section to `docs/plans/TODO.md` before implementation, preserving all existing entries.
3. Add reviewed pins/model-catalog support and unit tests.
4. Build the isolated runtime installer and pass the real one-phrase compatibility spike.
5. Add TTS config/domain/service/worker code and deterministic unit tests.
6. Add API endpoint, status, errors, and stubbed API tests.
7. Add the reusable UI panel and settings, then UI tests.
8. Add docs, license notices, ignore rules, generated artifacts, and changelog.
9. Run the complete verification matrix below.
10. Remove this feature from `docs/plans/TODO.md` immediately before its commit.
11. Bump the product version with `scripts/bump_version.py bump minor --type feat` (it writes `pyproject.toml`, `src/sa_app/__init__.py` and the CHANGELOG entry), then commit only this feature as `feat(sesatlas {version}): add isolated Antalia TTS` with a short body. Do not include unrelated working-tree changes.

## 12. Verification commands

From the repository root:

```bash
.venv/bin/python scripts/bump_version.py check
.venv/bin/python -m pytest tests/unit/test_tts.py tests/unit/test_tts_engines.py tests/unit/test_tts_worker.py
.venv/bin/python -m pytest tests/unit/test_config.py tests/unit/test_download_models.py tests/unit/test_model_catalog.py
.venv/bin/python -m pytest tests/integration/test_api.py tests/integration/test_api_security_controls.py
.venv/bin/python -m pytest tests/integration/test_ui_smoke.py
.venv/bin/python -m ruff check .
.venv/bin/python -m mypy
make quality
```

Then, only in the prepared Python 3.12 TTS environment with downloaded assets:

```bash
python3.12 scripts/install_tts_runtime.py --runtime-dir .venv-tts --models-dir models
.venv/bin/python scripts/download_models.py tts --models-dir models
SESATLAS_RUN_TTS_INTEGRATION=1 .venv/bin/python -m pytest tests/integration/test_tts_antalia.py
```

Also verify that the normal SesAtlas environment can import `sa_tts` and create the application with `tts.enabled: false` while `torch`, `turkish_tts`, and `bigvgan` are unavailable.

## 13. Non-goals

- zero-shot voice cloning or arbitrary speaker IDs;
- multilingual or English synthesis;
- streaming HTTP synthesis;
- a persistent Antalia daemon;
- automatic weight updates;
- automatic environment creation during normal SesAtlas installation;
- adding Torch/Antalia/BigVGAN to SesAtlas's base or `full` dependency set;
- best-of-N seed selection (the release recipe has a separate evaluation selector, but it is not required for the first fixed-voice endpoint);
- combining TTS with speaker enrollment as if the generated voice were a real consented reference.

## 14. Working-tree safety

This is the standing rule from `AGENTS.md`, not a snapshot of any particular day: whatever is
already modified when the work starts is somebody else's work unless this plan says otherwise.

Before editing:

- inspect both staged and unstaged diffs for every overlapping file;
- make no cleanup, formatting, or formatting-only changes outside this feature;
- use targeted edits and inspect each resulting diff;
- never stage the whole working tree;
- verify the commit with `git show --stat` and confirm no unrelated or generated files are included.

## 15. Deferred TODO insertion

Plan mode did not modify `docs/plans/TODO.md`. After switching to an implementation agent, insert this exact task before coding and remove it immediately before the feature commit:

```text
feat: cloud0day3/antalia-1 tabanlı izole Python 3.12 Türkçe TTS — sabit ses, BigVGAN v2, API/UI, sentetik ses etiketi, model/runtime kurulumu, testler ve lisans belgeleri
```
