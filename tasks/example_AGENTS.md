# Agent Rules

## Project
ESP32-C3 energy monitoring device. Firmware (C++/Arduino), backend (Python/FastAPI), controller simulation (Python), web emulator, hardware prototypes.

## Context Refresh
Before planning or changing code, check current state with `git status`, `git log --oneline -10`, and `python3 scripts/version.py show`. Re‑read relevant implementation files and docs from disk instead of relying on cached memory.

## Repository Layout
| Directory | Purpose |
|---|---|
| `firmware/` | ESP32-C3 embedded firmware (C++/Arduino, PlatformIO) |
| `entako/` | Backend server — price proxy, device management, web UI, emulator page (Python/FastAPI) |
| `controller/` | Decision logic reference/simulation library (Python), shared by entako emulator |
| `docs/` | Architecture, requirements, hardware docs |
| `scripts/` | Build, test, version scripts |

Version files: `firmware/src/Version.h`, `entako/app/constants.py`, `controller/__init__.py`.

## Versioning (Mandatory)
Bump version **before** committing if you touched that component.

| File | Format |
|---|---|
| `firmware/src/Version.h` | `FW_VERSION_MAJOR.MINOR.PATCH` |
| `entako/app/constants.py` | `APP_VERSION` |
| `controller/__init__.py` | `__version__` |

Bump: Patch=bugfix/refactor, Minor=feature, Major=breaking (requires approval).

Commit message:
- Single module: `{type}({module} {version}): {description}`
- Multiple modules: list each, e.g.  
  `feat(entako 0.19.2, controller 0.1.1): add shared price API`
- No module touched (no bump): `{type}: {description}`

Types: `fix`, `docs`, `test`, `maint` (patch), `feat` (minor), `release` (major).  
Example: `fix(firmware 0.21.1): correct temperature timeout`

Tool: `python3 scripts/version.py bump <module> [--patch|--minor|--major]`

## Build & Test
| Component | Command |
|---|---|
| Firmware | `pio run -e main-app` in `firmware/` |
| Controller | `python3 -m controller.tests.test_scenarios` |
| Controller CLI | `python3 -m controller.main` |

Run relevant build/test before committing.

## Hard Constraints
- **No mocks** in production code. Use real data sources (WiFi, modem, DS18B20, RTC, APIs). If mock needed for local dev, gate behind `MOCK_ENABLED` defaulting `False`.
- **No magic numbers**. Name every constant (`PRICE_THRESHOLD_TL = 1500.0f`, `EPIAS_PUBLISH_HOUR_TR = 14`).
- **No stubs** for unimplemented features. Every code path must match a real spec.
- **No debug prints** in production paths (`Serial.print`, `g_debug.print`, `print()`).
- **No secrets** in source (API keys, passwords, tokens).
- **No force‑push**.

**Documentation:** Update docs in `docs/` when interfaces, config, or behavior changes.

**Before committing**, run through the items in `PRECOMMIT_CHECKLIST.md` (repo root).

## Code Style

**Python**
- Type hints on all signatures.
- f-strings only.
- PEP 8 (4-space indent, no wildcard imports).
- `async`/`await` for I/O.

**C++ (Firmware)**
- Functions/variables: `snake_case`.
- Classes: `PascalCase`.
- Include guards: `#pragma once`.
- Indent: 2 spaces.
- `.cpp` + matching `.h` in same directory.