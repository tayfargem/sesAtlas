PYTHON ?= python
CONFIG ?= config/application.yaml

.PHONY: install test test-integration lint type-check quality run benchmark rebuild-index docker-build
install:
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
run:
	SPEAKER_CONFIG=$(CONFIG) $(PYTHON) -m uvicorn speaker_recognition.api.app:app --host 0.0.0.0 --port 8000 --workers 1
benchmark:
	$(PYTHON) -m speaker_recognition.cli.main --config $(CONFIG) benchmark --manifest data/manifests/test.csv
rebuild-index:
	$(PYTHON) scripts/rebuild_index.py --config $(CONFIG)
docker-build:
	docker build -t speaker-recognition-poc .
