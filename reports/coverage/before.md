# Coverage baseline (before test expansion)

- Date: 2026-08-23
- Scope: `tests/unit` and `tests/integration/test_api.py`
- Command: `pytest tests/unit tests/integration/test_api.py --cov=speaker_recognition --cov-branch`
- Tests: 137 passed
- Combined line/branch coverage: 66.99% (displayed as 67%)
- Statement coverage: 70.91% (2,871 / 4,049 lines covered)
- Branch coverage: 50.91% (502 / 986 branches covered)
- Missing lines: 1,178

Machine-readable per-file details are stored in `before.json`.

Real-model integration tests are intentionally excluded because they require optional runtimes,
downloaded weights, and environment-specific compute. The baseline includes the deterministic API
integration module so HTTP routing and persistence behavior contribute to the measurement.
