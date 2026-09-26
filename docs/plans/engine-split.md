# SesAtlas engine separation — `src/sa_*` package plan

**Status: implemented.** Phases 1–4, 5a, 6 and 7 landed (`sa_core`, `sa_stt`, `sa_emotion`,
`sa_speaker`, the `sa_app` host layer with `config/assembly.py`, the reserved `sa_tts` slot,
and the deletion of the `speaker_recognition` compatibility package). Phase 5b — splitting
`api/app.py` into routers — is the one remaining item; until it lands, the routes are still
registered as closures inside `create_app`. The phase table below is kept as the record of how
the split was sequenced and what each commit contained.

## 1. Goal and success check

Goal: make each voice concern an engine that can be imported and used on its own
(`import sa_stt`, `import sa_emotion`, `import sa_speaker`, `import sa_tts`) while the
FastAPI/UI/CLI/benchmark host stays a thin control layer that composes them.

Success checks (all must pass at the end of the last phase):

1. `sa_stt` and `sa_emotion` are importable and usable with only `sa_core` + numpy/soundfile
   installed — no torch, onnxruntime, sherpa, faster-whisper required.
2. `sa_speaker` is usable headless: enroll → identify → verify → process without FastAPI,
   uvicorn, Jinja2, or the UI package present in the import graph.
3. A machine-checked boundary test proves no engine imports another engine, and no engine
   imports the host app or the legacy shim.
4. `ApplicationConfig` still loads every existing `config/*.yaml` unchanged, and all
   `/v1/*` + `/ui/*` routes behave exactly as at `0.50.1`.
5. Wheel contains all engine packages plus the compat shim; `make quality` and
   `pytest tests/integration` are green at every phase.

## 2. Current state (measured, not assumed)

16,665 LOC in one package, one distribution (`speaker-recognition-poc`, hatch maps
`packages = ["src/speaker_recognition"]`).

Import graph today (engines never import each other or the app — that part is already good):

| package | imports (same package excluded) |
|---|---|
| `stt` | config, exceptions, utils |
| `emotion` | audio, config, diarization, domain, exceptions, utils, vad |
| `vad` / `diarization` | audio, config, domain, exceptions, utils |
| `embedding` | config, domain, enrollment, exceptions, utils |
| `search` | config, domain, exceptions, matching, persistence, utils |
| `enrollment` | audio, config, diarization, domain, embedding, matching, persistence, search, utils, vad |
| `audio` | **config, domain, emotion, exceptions, pipeline** ← leaf importing leaves+composition |
| `api` / `cli` / `benchmark` | everything |

Three real coupling hubs, not directory layout, are what blocks independent use:

1. **`config/models.py` (605 lines)** — one `ApplicationConfig` aggregates 16 section models
   (`STTConfig`, `EmotionConfig`, `EmbeddingConfig`, …). Every engine must import the
   monolithic app config to get its own section.
2. **`domain/models.py` (350 lines)** — one module holds audio types, speaker types, emotion
   types, GSM/enrollment reports. Adding TTS would make it worse.
3. **`emotion/__init__.py` imports `create_vad` and `create_diarizer`** — the emotion engine
   reaches into concrete VAD/diarization factories at package import, so "emotion" is not
   usable without the speaker-side stack.
4. **`audio/live_stream.py`** imports `emotion` and `pipeline` (typing-only, but the arrow is
   backwards), and `pipeline.py` (385 lines) is a global composition root that both the API
   and the CLI reach into directly.
5. **`api/app.py` (2,369 lines)** mixes ~40 HTTP routes with orchestration; `data_sources.py`
   (739 lines) and `benchmark/` sit next to it with no layer boundary.

Reality check on scope: **TTS does not exist in code today.** There is no `tts/` package;
the only TTS artifact is the untracked `docs/plans/tts.md` (401 lines). So "moving TTS" is
reserving a package slot plus a config section, not moving files. TTS *implementation* stays
a separate, later phase.

## 3. Target layout (flat top-level packages, one distribution)

```text
src/
  sa_core/                       shared primitives, no engine imports
    audio/                       preprocessor, load/save, g711 (moved from utils/g711.py)
    vad/                         base ABC + pass-through + silero backend + factory
    diarization/                 base ABC + sherpa backend + postprocess + factory
    types.py                     AudioData, AudioStream, SpeechSegment,
                                  VadDetectionResult, DiarizedSegment, StageTiming
    exceptions.py                shared error taxonomy
    utils/                       device, speaker_ids, request_context, logging helpers
    config/                      StrictModel, AppConfig, PathsConfig, AudioConfig,
                                  VadConfig, DiarizationConfig, LoggingConfig
  sa_speaker/                    speaker engine
    embedding/  search/  enrollment/  persistence/
    identity.py                  (identification + verification, from identification.py)
    matching.py  calibration.py
    speaker_engine.py            SpeakerEngine facade: enroll / identify / verify /
                                  diarize / process / rebuild_index
    types.py                     SpeakerCandidate, SpeakerResult, ProcessingResult,
                                  VerificationResult, SpeakerProfile, SpeakerReference,
                                  QueryEmbeddingSet, EnrollmentResult, Batch*/Persona*/
                                  Recording*/Gsm* reports
    config.py                    Embedding/Search/Identification/Verification/
                                  Enrollment/SpeakerManagement sections
  sa_stt/                        (moved from stt/) types.py, base, engines, service, factory, config
  sa_tts/                        reserved: config section + package docstring only in this plan
  sa_emotion/                    (moved from emotion/) + factory import cut, types.py, config
  sa_app/                        host / control layer
    config/                      assembly.py (builds ApplicationConfig from engine sections),
                                  loader.py, fingerprint behavior
    orchestration/               (from pipeline.py) processing + service composition
    streaming/                   (from audio/live_stream.py) telephony/IVR stream handling
    api/                         routers split: speakers.py, stt.py, emotion.py, analysis.py,
                                  system.py, ui.py + workflows.py, jobs.py, executor, worker,
                                  playback, exception_handlers, serializers
    ui/                          templates/ + static/ (unchanged assets)
    cli/  benchmark/  application/  data_sources.py  resources.py  versions.py
  speaker_recognition/           temporary compat shim (re-exports only), removed in phase 7
```

## 4. Answers to the three open questions

**Flat `sa_*` names, one distribution — accepted.** `sa_core`, `sa_speaker`, `sa_stt`,
`sa_tts`, `sa_emotion`, `sa_app`, plus the `speaker_recognition` shim for the 0.5x line.
One wheel, one `pip install`, seven import packages, and splitting into real distributions
later is a packaging-only change with no rename.

**VAD and diarization: keep them in `sa_core`, do not make them packages.** Reasoning:
they are ~250 LOC of signal primitives with no independent consumer (STT does not use them),
so a top-level `sa_vad`/`sa_diarization` would add import surface without adding
independence. The actual defect is not the package — it is that *emotion imports the
concrete factories*. Fix that instead:

- `sa_emotion` imports only `sa_core.vad.base.VoiceActivityDetector` and
  `sa_core.diarization.base.SpeakerDiarizer` ABCs, and treats them as **optional injected
  collaborators** (plain numpy windowing works with neither).
- Backend construction (`create_vad`, `create_diarizer`) moves to `sa_app/orchestration/`.

That gives the independence you asked for with less structure. Promote VAD/diarization to
their own packages later only if a second consumer outside this repo appears.

**"Move dashboard or control logic under src" — clarified.** Both are already under `src/`
(`speaker_recognition/ui/` and `api/app.py` + `pipeline.py`). The problem is layering, not
location, so phase 5 does the split: `sa_app` becomes the only control layer, `api/app.py`
is split into focused routers, `pipeline.py` becomes `sa_app/orchestration/`, and the
benchmark/CLI/dashboard stay there. Engines never see FastAPI, Jinja2, or HTTP types.

## 5. Boundary rules (machine-checked, not conventions)

`tests/unit/test_architecture_boundaries.py` parses imports with `ast` and fails if:

- `sa_core` imports any `sa_*` package other than itself.
- `sa_speaker` / `sa_stt` / `sa_emotion` / `sa_tts` import another engine package.
- any engine imports `sa_app`, or `speaker_recognition` (the shim), or `fastapi`,
  `jinja2`, `uvicorn`, `nicegui`.
- `sa_app` is not allowed to be imported by `sa_core`.

Second test: `tests/unit/test_engine_import_isolation.py` imports each engine in a
subprocess with `torch`, `onnxruntime`, `sherpa_onnx`, `faster_whisper`, `funasr` blocked in
`sys.meta_path`, proving heavy backends stay lazy.

## 6. Contracts that must not change

- **YAML config keys stay byte-identical.** `config/models.py` section models move into
  engine packages, but `ApplicationConfig` is still assembled in `sa_app/config/assembly.py`
  with the same field names, defaults, validation, and fingerprint. `config/*.yaml` is not
  edited in any phase.
- **`/v1/*` JSON contracts, bearer auth, status codes, and job states are untouched.**
- **UI routes/templates/static are untouched** in phases 1–4; only imports move in phase 5.
- **`speaker_recognition` shim re-exports every previously public name**, so the 400+
  existing tests and `scripts/*.py` stay green during the migration; tests are re-pointed to
  the new homes phase by phase, and only `tests/unit/test_architecture_boundaries.py`
  asserts the shim never grows new logic (it must stay import-only, no factories, no
  business logic).

## 7. Phased commit plan

One self-contained commit per phase; each is independently revertable. **Version numbers are
not planned here** — per owner instruction the version is decided at commit time from the
change type, and `scripts/bump_version.py bump` assigns it. Each phase ends with: unit tests
added/updated, docs updated, `make quality PYTHON=.venv/bin/python`, `pytest tests/integration`,
wheel inspection, then commit.

**Every phase is `maint` (a patch bump).** `scripts/bump_version.py` only accepts
`fix | feat | release | docs | test | maint`, so the earlier `refactor`/`chore` labels would
have been rejected by the tool. A pure internal move with no API change is semver patch,
which is what `maint` expresses. If a phase genuinely adds a new public capability — the
phases that make `sa_stt` / `sa_speaker` importable on their own could be argued that way —
use `feat` for that phase and accept the minor bump.

| # | Commit type | Scope | Risk |
|---|---|---|---|

| 1 | `maint` | `git mv` audio, vad, diarization, utils, exceptions, shared domain types, core config sections → `sa_core`; shim re-exports | low (pure move) |
| 2 | `maint` | `stt/` → `sa_stt/` + own `types.py`/`config` | very low (already clean) |
| 3 | `maint` | `emotion/` → `sa_emotion/`; **cut `create_vad`/`create_diarizer` imports**, inject ABCs; composition moves to `sa_app` | medium (behavior-preserving refactor of service wiring) |
| 4 | `maint` | embedding, search, matching, calibration, identification, enrollment, persistence → `sa_speaker`; add `SpeakerEngine` facade replacing direct `pipeline`/`identification` use | medium-high (largest surface, ~3,300 LOC) |
| 5 | `maint` | `api/`, `ui/`, `cli/`, `benchmark/`, `application/`, `data_sources.py`, `pipeline.py`→`orchestration/`, `live_stream.py`→`streaming/`, `config/assembly.py`; split `api/app.py` 2,369 lines into routers | medium-high (needs its own review) |
| 6 | `maint` | hatch `packages`, mypy `packages`, ruff `known-first-party`, entry point `sa_app.cli.main:main`, `tts` extra slot, boundary + import-isolation tests | low |
| 7 | `maint` | delete shim, re-point remaining `scripts/` + tests, docs/README/architecture update, deprecation note removed | medium (only after phases 1–6 are stable) |

Phases 1–6 keep the shim, so the repo is never in a broken-import state; the user's
unrelated staged/formatting work stays out of every commit.

### Suggested ordering tweak

Phase 4 (speaker) and phase 5 (app) are the two risky ones. If you want lower risk per
commit, split phase 4 into 4a (`embedding` + `search` + `matching` + `calibration` +
`identification`) and 4b (`enrollment` + `persistence` + `SpeakerEngine` facade), which adds
one patch-level commit but keeps each reviewable.

## 8. TTS handling in this plan

- `sa_tts` is created in phase 6 as a package with only a docstring, a `TTSConfig` section
  (mirroring `docs/plans/tts.md`'s typed contract), and a boundary-test entry.
- TTS *implementation* (runtime installer, model download, isolated child process, API/UI
  wiring) is a separate feature phase after the split, still governed by
  `docs/plans/tts.md`. No TTS code is written during phases 1–7.

## 9. Risks and rollback

- **Import churn is the main cost.** Mitigation: `git mv` for moves, one mechanical import
  rewrite per package, then hand-fix; never rewrite imports and behavior in the same commit.
- **Cycle risk** `sa_core` ↔ engines: the only known backwards arrow is
  `audio/live_stream.py` (typing-only imports of `emotion`/`pipeline`) — it moves to
  `sa_app/streaming/` in phase 5, which is why phase 1 leaves it in `sa_app`-neutral
  territory as `sa_core/audio/live_stream.py` with `TYPE_CHECKING` imports rewritten to the
  new package names.
- **Silent behavior drift** in the emotion wiring (phase 3) and speaker facade (phase 4):
  covered by existing emotion/speaker unit tests plus new tests asserting identical results
  before/after injection points.
- Rollback: every phase is one commit, so `git revert <phase>` restores a working state.
- Packaging: hatch `packages` list is the only build change; verified by wheel inspection
  per phase.

## 10. Non-goals / deferred

- No new features, no API redesign, no config file edits, no UI redesign.
- No multi-distribution publishing (only if you later want per-engine wheels).
- No TTS implementation.
- No removal of `/v1/*` or benchmark execution controls.

## 11. Working-tree safety (current repo state)

Before any phase starts:

- Check `git status --short` first. The tree was clean at `0.57.2`; if it is not, the staged
  and unstaged files belong to someone else's work — never fold them into a phase commit.
  Use `git commit --only <paths>` (or `git add -p`) to isolate the phase.
- Leave `docs/plans/tts.md` and the root-level `revizeUI.md` untouched. Both are tracked
  now, not untracked; `revizeUI.md` is the rejected React proposal and stays only as the
  record of what was considered.
- Verify each rewritten commit with `git show --stat` for leaked unrelated files.

## 12. Documentation updates per phase

- `docs/architecture/architecture.md`: new package map + dependency-direction rules.
- `docs/interface/api-and-ui.md`: no contract change; note engine boundaries.
- `docs/interface/ui-standard.md` (current UI standard): its paths change, it is a different scope.
- New `docs/engines/README.md`: what each engine owns, how to use it headless, config section, and
  the boundary rules.
- `CHANGELOG.md`: one entry per phase version.
