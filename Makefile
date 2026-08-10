PYTHON ?= python
CONFIG ?= config/application.yaml
BUMP ?= patch

.PHONY: hooks install test test-integration lint type-check quality version-bump run benchmark rebuild-index docker-build
hooks:
	git config core.hooksPath .githooks
install: hooks
	$(PYTHON) -m pip install -c constraints/compatible.txt -e ".[full,dev]"
test:
	$(PYTHON) -m pytest tests/unit
test-integration:
	$(PYTHON) -m pytest tests/integration
lint:
	$(PYTHON) -m ruff check .
type-check:
	$(PYTHON) -m mypy src
quality: test lint type-check
version-bump:
	$(PYTHON) scripts/bump_version.py bump $(BUMP)
run:
	SPEAKER_CONFIG=$(CONFIG) $(PYTHON) -m uvicorn speaker_recognition.api.app:app --host 0.0.0.0 --port 8000 --workers 1
benchmark:
	$(PYTHON) -m speaker_recognition.cli.main --config $(CONFIG) benchmark --manifest data/manifests/test.csv
rebuild-index:
	$(PYTHON) scripts/rebuild_index.py --config $(CONFIG)
docker-build:
	docker build -t speaker-recognition-poc .
