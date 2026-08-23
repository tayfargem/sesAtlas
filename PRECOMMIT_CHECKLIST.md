# Pre-commit Checklist

- [ ] Re-read `git status --short`; only intended files are staged.
- [ ] `.venv\\Scripts\\python -m pytest tests/unit` passes.
- [ ] `.venv\\Scripts\\python -m ruff check .` passes.
- [ ] `.venv\\Scripts\\python -m mypy src` passes.
- [ ] Relevant integration tests pass when optional runtimes/models are available.
- [ ] New behavior and bug fixes have deterministic tests.
- [ ] Optional dependencies remain lazy and produce actionable selection-time errors.
- [ ] No secrets, recordings, transcripts, databases, indexes, model weights, debug prints,
  generated coverage output, or other runtime artifacts are staged.
- [ ] Configuration/API/CLI/artifact behavior changes are documented.
- [ ] `python scripts/bump_version.py check` confirms project/package versions match and Semantic
  Versioning is appropriate.
- [ ] The completed item is removed from `tasks/todo.list`.
- [ ] Commit type is one of `fix`, `feat`, `release`, `docs`, `test`, `maint`; subject contains
  `sesatlas <version>` and the commit has a short explanatory body.
- [ ] No force-push is used.
