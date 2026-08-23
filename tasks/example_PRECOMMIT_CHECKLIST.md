# Pre-commit Checklist

Run through every item before staging/committing:

- [ ] **Build** – `pio run -e main-app` in `firmware/` succeeds.
- [ ] **Tests** – `python3 -m controller.tests.test_scenarios` passes (if available).
- [ ] **No debug prints** – no `Serial.print`, `g_debug.print`, or `print()` left in production paths.
- [ ] **No secrets** – no API keys, passwords, tokens in source files.
- [ ] **Versions bumped** – run `python3 scripts/version.py check` to verify all changed components have their version files updated.
- [ ] **Commit message format** – starts with a valid type (`fix`, `feat`, `release`, `docs`, `test`, `maint`) and includes `{module} {version}` for every bumped module (e.g. `fix(firmware 0.21.1): ...` or `feat(entako 0.19.2, controller 0.1.1): ...`).
- [ ] **Docs updated** – if behaviour, config, or interfaces changed, update the relevant files in `docs/`.
- [ ] **No force‑push** – use `git push` (never `--force`).

> **Tip:** The pre‑commit hook (if installed) runs the build and version checks automatically. You can install it with `./scripts/install_hooks.sh`.