# SesAtlas Agent Guide

## Session start

Before planning or editing, run `git status --short`, `git log --oneline -10`, and
`python scripts/bump_version.py check`. Re-read the relevant source, tests, configuration,
and documentation from disk. Preserve unrelated user changes.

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

## Design constraints

- Keep optional model backends behind the existing abstract interfaces and factories.
- Do not import optional heavyweight dependencies at module import time. Raise an actionable
  error only when the corresponding backend is selected.
- Keep domain and service code independent of NiceGUI/FastAPI presentation details.
  Layering rules are encoded in `tests/unit/test_architecture_boundaries.py`: when a new
  dependency rule appears, add a case there instead of only writing it down here.
- Put user-selectable behavior in typed configuration; avoid hard-coded paths and model IDs.
- Use `pathlib.Path`, type every public signature, and avoid mutable global state.
- Never add secrets, downloaded model weights, recordings, transcripts, databases, or indexes.
- Update relevant docs when configuration, behavior, CLI/API, or artifact layouts change.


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
6. **Prove it runs.** Name the success check before you start, not after. Convert a
   task into a verifiable goal, then loop until that check passes. Never mark work
   done on a claim; mark it done on an observation. Every behavior change ships with a
   deterministic test: extend the existing `tests/unit/test_<module>.py` for the module
   you touched, and make bug fixes add a regression test that fails on the pre-fix code.
7. **Keep coverage honest.** After touching `src/`, run `make coverage`. The per-file
   guard in `tests/unit/test_coverage_completeness.py`, the `fail_under` gate, and
   `docs/operations/COVERAGE.md` must not regress, and new branches are expected to be
   exercised. When coverage genuinely cannot move, say why in the commit body instead of
   accepting the drop quietly.

## Versioning and commits

The project version is synchronized in `pyproject.toml` and `src/sa_app/__init__.py`.
The application package roots are `sa_core`, `sa_stt`, `sa_emotion`, `sa_speaker`, `sa_tts`
(reserved) and `sa_app`.
Use Semantic Versioning. SesAtlas has no 1.0.0 release yet, so MAJOR stays 0 during
active development:

- patch: fixes, refactors, docs, tests, or maintenance;
- minor: backward-compatible features (and breaking changes while pre-1.0);
- major: a 1.0.0 release, only on explicit owner approval, and only via
  `SESATLAS_APPROVE_MAJOR=1` (the tool refuses a major bump without it).

Allowed commit types are `fix`, `feat`, `release`, `docs`, `test`, and `maint`.
Use `{type}(sesatlas {version}): {summary}` and add a short body explaining the main change.
Every completed task should be removed from `docs/plans/TODO.md` immediately before its
commit.
Use `scripts/bump_version.py bump` for future automated bumps; it enforces major/release,
minor/feat, and patch/fix|docs|test|maint pairings.

Version numbers increment once per commit: each commit carries a version that has not been
used before on this branch (e.g. `fix(sesatlas 0.9.4)` → `fix(sesatlas 0.9.5)` →
`docs(sesatlas 0.9.6)`), never a repeat of the current version. Bump the version files
(`pyproject.toml`, package `__init__`, CHANGELOG entry) inside the first commit that uses the
new version.

Preserve unrelated working-tree changes (for example a user's `.gitignore` edit) and never
fold them into a commit. When rewriting unpushed history with `rebase`/`amend`
(`--autostash` especially), review the rewritten commits with `git show --stat` for leaked
unrelated files and restore them to the working tree.

## Verification

Run checks from the repository root. Prefer the `make` targets; they use the project
virtual environment when one exists and otherwise the interpreter on `PATH` (the virtual
environment lives at `.venv\Scripts\python.exe` on Windows and `.venv/bin/python`
elsewhere, so the raw interpreter path differs by platform):

- Unit tests: `make test`
- Lint: `make lint`
- Format: `make format` (run `ruff format .` to fix)
- Types: `make type-check`
- Coverage, after touching `src/`: `make coverage` — regenerates
  `docs/operations/COVERAGE.{md,html}` and the `coverage.json` that the per-file guard
  in `tests/unit/test_coverage_completeness.py` reads
- Full local quality gate: `make quality`
- Integration tests: `make test-integration` only when their optional dependencies and
  model assets are installed.

Read and apply the pre-commit checklist in `CONTRIBUTING.md` before every commit.
