PYTHON ?= python
CONFIG ?= config/application.yaml
BUMP ?= patch
TYPE ?= fix
DESCRIPTION ?= automated version bump
DETAILS ?= Keep project and package version metadata synchronized.
MODELS ?= default
INSTALL_MODELS ?= false

.PHONY: hooks install install-models test test-integration lint type-check quality version-bump run benchmark rebuild-index docker-build
hooks:
	git config core.hooksPath .githooks
install:
	$(PYTHON) scripts/install_project.py --models $(MODELS)
install-models:
	$(PYTHON) scripts/install_project.py --skip-dependencies --skip-hooks --models $(MODELS)
test:
	$(PYTHON) -m pytest tests/unit tests/integration/test_api.py tests/integration/test_pipeline.py tests/integration/test_benchmark.py tests/integration/test_faiss_parity.py
test-integration:
	$(PYTHON) -m pytest tests/integration
lint:
	$(PYTHON) -m ruff check .
type-check:
	$(PYTHON) -m mypy
quality: test lint type-check
version-bump:
	$(PYTHON) scripts/bump_version.py bump $(BUMP) --type $(TYPE) --description "$(DESCRIPTION)" --details "$(DETAILS)"
run:
	SPEAKER_CONFIG=$(CONFIG) $(PYTHON) -m uvicorn speaker_recognition.api.app:app --host 0.0.0.0 --port 8000 --workers 1
benchmark:
	$(PYTHON) -m speaker_recognition.cli.main --config $(CONFIG) benchmark --manifest data/manifests/test.csv
rebuild-index:
	$(PYTHON) scripts/rebuild_index.py --config $(CONFIG)
docker-build:
	docker build --build-arg INSTALL_MODELS=$(INSTALL_MODELS) -t speaker-recognition-poc .
