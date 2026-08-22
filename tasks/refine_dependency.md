# Dependency Management Refactoring Guide

**Goal:** Simplify the project's dependency management by eliminating the redundant `constraints/` folder and using `pyproject.toml` as the **single source of truth** for all dependencies, while keeping the installation script functional and developer-friendly.

## Why This Change?
- `constraints/compatible.txt` and `constraints/requirements.txt` duplicate the version ranges already defined in `pyproject.toml`.
- Maintaining two separate files leads to drift and confusion.
- `pyproject.toml` is the modern standard for Python project metadata and dependencies, and `pip` fully supports it.
- The existing `install_project.py` script uses `-c constraints/compatible.txt`, which is unnecessary when the same constraints are already in `pyproject.toml`.

## Required Changes

### 1. Delete the `constraints/` folder
Remove the entire directory and its contents:
```bash
rm -rf constraints/
```
This eliminates the duplication entirely.

### 2. Update `scripts/install_project.py`
The script currently runs:
```python
run(
    (
        sys.executable,
        "-m",
        "pip",
        "install",
        "-c",
        "constraints/compatible.txt",   # <-- remove this line
        "-e",
        f".[{extras}]",
    )
)
```
**Change to:**
```python
run(
    (
        sys.executable,
        "-m",
        "pip",
        "install",
        "-e",
        f".[{extras}]",
    )
)
```

**Rationale:** `pip install -e .` already reads the `dependencies` and `optional-dependencies` from `pyproject.toml`. The `-c` constraint file adds no value because the version bounds are already in the `pyproject.toml` ranges.

---

### 3. (Optional) Generate a Lock File for Reproducible Builds
While not strictly required, you can create a lock file for CI or production deployments. This gives you the flexibility of broad ranges (in `pyproject.toml`) and exact versions (in the lock file).

**Using `pip-tools`:**
```bash
pip install pip-tools
pip-compile pyproject.toml -o requirements.lock
```
Then in CI, use `pip install -r requirements.lock`.

**Using `uv` (faster):**
```bash
uv pip compile pyproject.toml -o requirements.lock
```

If you adopt a lock file, you can modify `install_project.py` to optionally install from it with a flag, but for development the editable install remains simplest.

---

### 4. Update CI / Documentation (if applicable)
If any CI scripts, Dockerfiles, or README files reference the `constraints/` folder, update them to use the `pyproject.toml` or the new lock file. For example:

- Replace `pip install -r constraints/requirements.txt` with `pip install -e .` (or `pip install -e ".[full]"`).
- Remove any `--constraint` flags pointing to the old folder.

---

## Resulting Simplified Setup

- **Single dependency file:** `pyproject.toml` contains all runtime and development dependencies with their version ranges.
- **Installation:** `pip install -e .[dev]` (or `.[full]`) installs everything directly from `pyproject.toml`.
- **No duplicate constraints:** The `constraints/` folder is gone, reducing maintenance overhead.
- **Reproducibility** can be achieved via an optional lock file without cluttering the source with duplicate version files.

---

## Summary of Changes to Make

| File / Folder               | Action                                                   |
|-----------------------------|----------------------------------------------------------|
| `constraints/`              | Delete entirely                                          |
| `scripts/install_project.py`| Remove the `-c constraints/compatible.txt` argument from the `pip install` command. |

All other scripts remain unchanged; they do not depend on the constraints files.

---

## Verification
After making these changes, run the updated installation script:

```bash
python scripts/install_project.py --models default
```

This should successfully install the project and its models, using the version ranges from `pyproject.toml` without any external constraint file.

**You now have a clean, modern, single‑file dependency management system.**