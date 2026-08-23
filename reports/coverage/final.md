# Coverage result (after test expansion)

- Date: 2026-08-23
- Scope: `tests/unit` and `tests/integration/test_api.py`
- Command: `pytest tests/unit tests/integration/test_api.py --cov=speaker_recognition --cov-branch`
- Tests: 148 passed (+11)
- Combined line/branch coverage: 69.59% (displayed as 70%, +2.60 points)
- Statement coverage: 73.50% (2,976 / 4,049 lines covered, +105 lines)
- Branch coverage: 53.55% (528 / 986 branches covered, +26 branches)
- Missing lines: 1,073 (-105)

Machine-readable per-file details are stored in `final.json`.

Added deterministic tests cover STT adapter normalization/selection, transcript persistence,
calibration policies, benchmark metrics, and timing cleanup behavior. STT engine coverage rose from
17% to 80%; its factory, calibration, benchmark metrics, and timing modules now reach 100%.

Remaining low-coverage areas are mainly optional real-model adapters (FAISS, CAM++, ECAPA,
ReDimNet2, Silero and model-backed benchmark runners). They belong in opt-in integration jobs,
because unit tests should not download weights or claim model-runtime compatibility through mocks.
