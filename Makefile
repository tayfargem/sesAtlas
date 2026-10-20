# Interpreter policy mirrors .githooks find_python: an explicit PYTHON=... wins,
# then the project virtualenv (Windows, then POSIX), then python3/python on PATH.
PYTHON ?= $(firstword $(wildcard .venv/Scripts/python.exe) $(wildcard .venv/bin/python) python3 python)
CONFIG ?= config/base.yaml
# `make run` must not force SPEAKER_CONFIG: the loader prefers .gui-local.json
# (what the admin screen's "Save and apply" writes) unless the variable is set,
# and an unconditional assignment here would silently discard those saved
# settings on every launch. An explicit CONFIG=... on the command line still
# opts in; the ?= default above is for the other targets that read it.
ifeq ($(origin CONFIG),command line)
RUN_CONFIG = SPEAKER_CONFIG=$(CONFIG)
endif
BUMP ?= patch
TYPE ?= fix
DESCRIPTION ?= automated version bump
DETAILS ?= Keep project and package version metadata synchronized.
MODELS ?= default
INSTALL_MODELS ?= false
# Same targets as the coverage job in .github/workflows/coverage.yml and the
# tests job in quality.yml, so local and CI coverage share one baseline.
TEST_TARGETS ?= tests/unit tests/integration/test_api.py tests/integration/test_pipeline.py tests/integration/test_benchmark.py tests/integration/test_faiss_parity.py

.PHONY: hooks install install-models test test-unit test-integration coverage lint format type-check quality version-check version-bump run run-demo benchmark benchmark-turkish rebuild-index docker-build demo clean
hooks:
	git config core.hooksPath .githooks
install:
	$(PYTHON) scripts/install_project.py --models $(MODELS)
install-models:
	$(PYTHON) scripts/install_project.py --skip-dependencies --skip-hooks --models $(MODELS)
# Deterministic suite only; `test` below also runs the API/pipeline/benchmark/
# faiss-parity smoke files from TEST_TARGETS, matching the CI baseline.
test-unit:
	$(PYTHON) -m pytest tests/unit
test:
	$(PYTHON) -m pytest $(TEST_TARGETS)
coverage:
	$(PYTHON) -m pytest $(TEST_TARGETS) --cov=sa_app --cov=sa_core --cov=sa_emotion --cov=sa_speaker --cov=sa_stt --cov=sa_tts --cov-report=term-missing --cov-report=xml --cov-report=html --cov-report=json
	$(PYTHON) scripts/coverage_summary.py coverage.json
	$(PYTHON) scripts/render_coverage_report.py coverage.json
	$(PYTHON) scripts/theme_htmlcov.py htmlcov
test-integration:
	$(PYTHON) -m pytest tests/integration
lint:
	$(PYTHON) -m ruff check .
format:
	$(PYTHON) -m ruff format --check .
type-check:
	$(PYTHON) -m mypy
quality: test lint format type-check
version-check:
	$(PYTHON) scripts/bump_version.py check
version-bump:
	$(PYTHON) scripts/bump_version.py bump $(BUMP) --type $(TYPE) --description "$(DESCRIPTION)" --details "$(DETAILS)"
run:
	$(RUN_CONFIG) $(PYTHON) -m uvicorn sa_app.api.app:app --host 0.0.0.0 --port 8000
run-demo:
	SPEAKER_CONFIG=config/demo.yaml $(PYTHON) -m uvicorn sa_app.api.app:app --host 0.0.0.0 --port 8000
benchmark:
	$(PYTHON) -m sa_app.cli.main --config $(CONFIG) benchmark --manifest data/manifests/test.example.csv
benchmark-turkish:
	$(PYTHON) -m sa_app.cli.main --config config/base.yaml --set app.mode=benchmark --set app.device=cpu --set paths.database=data/database/benchmark-turkish.db --set paths.index=data/indexes/benchmark-turkish.faiss --set audio.prefer_channel_separation=false --set audio.max_duration_seconds=25 --set embedding.provider=redimnet2 --set embedding.model=b2 --set search.backend=numpy --set search.metric=cosine benchmark --manifest data/manifests/test.example.csv
demo:
	$(PYTHON) -m sa_app.cli.main --config config/base.yaml --set app.device=cpu --set vad.enabled=false --set embedding.provider=fake --set embedding.device=cpu --set embedding.min_segment_seconds=0.1 --set search.backend=numpy --set search.metric=cosine identify
rebuild-index:
	$(PYTHON) scripts/rebuild_index.py --config $(CONFIG)
clean:
	find . -type d \( -name __pycache__ -o -name '*.egg-info' \) -prune -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache .mypy_cache .coverage coverage.xml htmlcov build dist
	rm -rf reports
# Profile one-liners (see docs/architecture/configuration.md):
# benchmark: --set app.mode=benchmark --set app.device=cpu --set embedding.provider=redimnet2 --set search.backend=numpy --set search.metric=cosine
# full: --set app.mode=full --set app.device=cuda --set diarization.enabled=true --set embedding.device=cuda
# redimnet2-windows: --set app.device=cpu --set embedding.provider=redimnet2 --set search.backend=numpy
# ser-benchmark: --set app.mode=emotion --set search.enabled=false --set embedding.provider=fake --set benchmark.models=emotion2vec_plus_base
docker-build:
	docker build --build-arg INSTALL_MODELS=$(INSTALL_MODELS) -t sesatlas-poc .
