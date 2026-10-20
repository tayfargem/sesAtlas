# SesAtlas Agent Guide

## Session start

Before planning or editing, run `git status --short`, `git log --oneline -10`, and `make version-check`. Re-read the relevant source, tests, configuration, and documentation from disk. Preserve
unrelated user changes.

## Repository map

- `src/`: application package root; adapters are grouped by capability.
- `src/sa_core/`, `src/sa_stt/`, `src/sa_emotion/`, `src/sa_speaker/`, `src/sa_tts/`: engine
  packages, one per capability.
- `src/sa_app/`: host layer — configuration, services, and the `sa_app/api/` FastAPI surface
  (`api/routers/ui.py` serves the server-rendered operator UI).
- `config/`: layered YAML configuration profiles.
- `tests/unit/`: deterministic tests that do not download models.
- `tests/integration/`: tests that may require optional runtimes or model weights.
- `scripts/`: installation, model, benchmark, and version utilities.
- `docs/`: architecture, behavior, configuration, and operational guidance.
- `data/`: runtime inputs and generated artifacts; keep large/private data out of Git.

## Consult before editing

- Browser UI: `docs/interface/ui-standard.md` first — it is binding (no-JS fallbacks,
  server-rendered HTML as the single source of truth, accessibility part of "done",
  no build step, no SPA framework).
- Configuration behavior and profiles: `docs/architecture/configuration.md`.
- Endpoints and screens: `docs/interface/api-and-ui.md`.
- Package layout and dependency direction: `docs/architecture/architecture.md`.
- Before a change that touches a runtime quirk or a third-party contract, read
  `docs/operations/lessons-learned.md` — several Design constraints below were
  promoted from it.

## Design constraints

- Keep optional model backends behind the existing abstract interfaces and factories.
- Do not import optional heavyweight dependencies at module import time. Raise an actionable
  error only when the corresponding backend is selected.
- Keep domain and service code independent of NiceGUI/FastAPI presentation details.
  Layering rules are encoded in `tests/unit/test_architecture_boundaries.py`: when a new
  dependency rule appears, add a case there instead of only writing it down here.
- Put user-selectable behavior in typed configuration; avoid hard-coded paths and model IDs.
- Use `pathlib.Path`, type every public signature, and avoid mutable global state.
- Markdown docs: wrap prose at up to 200 characters and keep every logical line on a single
  physical line — never break a table row or a long row onto a new line for readability.
- An assembled configuration is immutable in-process: `StrictModel` is frozen, so a
  settings tree can never be written to after validation. `state.apply` swaps whole
  trees atomically and adopts the runtime's effective tree (calibrated thresholds,
  propagated saturation); build variants with `overlay_config`/`model_copy`, never by
  assignment. Operator-saved settings (`.gui-local.json`) are a separate, deliberate
  persistence path.
- Shared module-level caches must be thread-safe from birth (`threading.Lock` or
  `functools.lru_cache`); the API process serves requests on multiple threads.
- Heavy local inference runs in the supervised child process (`api.inference_executor`),
  never in the API worker; correlate errors with the request ID.
- Validate untrusted input at the boundary with typed Pydantic schemas, then trust the
  typed values inside services. Never `eval`, `exec`, or deserialize untrusted input.
- Never add secrets, downloaded model weights, recordings, transcripts, databases, or indexes.
- Update relevant docs when configuration, behavior, CLI/API, or artifact layouts change,
  refreshing the `Status verified:` stamp on reference documents (see `docs/README.md`).

## Behavioral Rules

Bias toward caution over speed. Use judgment on trivial tasks.

1. **Think before coding.** State assumptions. Present alternatives and their
   tradeoffs, do not pick silently. Push back when warranted. If unclear, stop and
   ask - never hide confusion.
2. **Simplicity first.** Minimum code that solves the problem. No speculative features,
   no abstractions for single-use code, no handling for impossible cases.
3. **Surgical changes.** Touch only what the task requires. Do not "improve" adjacent
   code, comments, or formatting. Every changed line traces to the request.
4. **Root causes only.** No temporary patches, no workarounds around a hook.
5. **Dead code.** Leave pre-existing dead code alone - mention it, do not delete it.
   Remove only orphans your own change created.
6. **Prove it runs.** Name the success check before you start and loop until it passes
   by observation, never on a claim. Every behavior change ships with a deterministic
   test in `tests/unit/`, co-located with the module's existing tests or under a
   feature-named file — never a 1:1 mirror file that only moves the coverage number.
   Bug fixes add a regression test that fails on the pre-fix code.
7. **Keep coverage honest.** After touching `src/`, run `make coverage`: the per-file
   guard, the `fail_under` gate, and `docs/operations/COVERAGE.md` must not regress, and
   new branches must be exercised. If coverage genuinely cannot move, say so in the
   commit body.
8. **Report failures honestly.** When a check you cannot fix fails or skips, name the
   command and its output in the commit body or the handback. A skipped gate is not a
   passing one: `importorskip` and marker-gated integration tests silently disappear, so
   state plainly which coverage you actually observed. Never report done on a claim.

## Versioning and commits

Bump versions with `scripts/bump_version.py bump` (or `make version-bump`): it synchronizes `pyproject.toml`, `src/sa_app/__init__.py`, and the CHANGELOG, and enforces the rules below.

- Semantic Versioning; MAJOR stays 0 until the 1.0.0 release, which needs explicit owner
  approval via `SESATLAS_APPROVE_MAJOR=1`.
- Level/type pairing: patch ↔ `fix`/`docs`/`test`/`maint`, minor ↔ `feat`, major ↔ `release`.
- Commit format: `{type}(sesatlas {version}): {summary}` plus a short body explaining the
  main change. Every commit carries a version new to this branch, never a repeat.
- Remove the completed task from `docs/plans/TODO.md` immediately before its commit.
- Never fold unrelated working-tree changes into a commit. After rewriting unpushed history
  with `rebase`/`amend`, review with `git show --stat` and restore any leaked files.

## Verification

Run checks from the repository root with the `make` targets; they use the project virtual environment when one exists and otherwise the interpreter on `PATH` (`.venv\Scripts\python.exe` on Windows,
`.venv/bin/python` elsewhere):

- Unit tests (deterministic): `make test-unit`
- Unit tests plus the API/pipeline/benchmark/faiss-parity smoke subset: `make test`
- Lint: `make lint`
- Format: `make format` (run `ruff format .` to fix)
- Types: `make type-check`
- Coverage, after touching `src/`: `make coverage` — regenerates
  `docs/operations/COVERAGE.{md,html}` and the `coverage.json` that the per-file guard
  in `tests/unit/test_coverage_completeness.py` reads. The guard requires every module
  to be measured with at least one covered line; the 72% branch-aware total is the
  binding floor — thin modules are tracked debt, not gate failures.
- Full local quality gate: `make quality`
- Version sync: `make version-check` — `pyproject.toml` and `src/sa_app/__init__.py` agree
- Integration tests: `make test-integration` only when their optional dependencies and
  model assets are installed.

Read and apply the pre-commit checklist in `CONTRIBUTING.md` before every commit.
