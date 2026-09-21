PYTHON ?= python
CONFIG ?= config/base.yaml
BUMP ?= patch
TYPE ?= fix
DESCRIPTION ?= automated version bump
DETAILS ?= Keep project and package version metadata synchronized.
MODELS ?= default
INSTALL_MODELS ?= false

.PHONY: hooks install install-models test test-integration coverage lint type-check quality version-bump run run-demo benchmark benchmark-turkish rebuild-index docker-build demo clean
hooks:
	git config core.hooksPath .githooks
install:
	$(PYTHON) scripts/install_project.py --models $(MODELS)
install-models:
	$(PYTHON) scripts/install_project.py --skip-dependencies --skip-hooks --models $(MODELS)
test:
	$(PYTHON) -m pytest tests/unit tests/integration/test_api.py tests/integration/test_pipeline.py tests/integration/test_benchmark.py tests/integration/test_faiss_parity.py
coverage:
	$(PYTHON) -m pytest tests/unit --cov=speaker_recognition --cov-report=term-missing --cov-report=xml --cov-report=html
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
run-demo:
	SPEAKER_CONFIG=config/base.yaml $(PYTHON) -m uvicorn speaker_recognition.api.app:app --host 0.0.0.0 --port 8000 --workers 1 --set app.device=cpu --set vad.enabled=false --set embedding.provider=fake --set search.backend=numpy
benchmark:
	$(PYTHON) -m speaker_recognition.cli.main --config $(CONFIG) benchmark --manifest data/manifests/test.csv
benchmark-turkish:
	$(PYTHON) -m speaker_recognition.cli.main --config config/base.yaml --set app.mode=benchmark --set app.device=cpu --set paths.database=data/database/benchmark-turkish.db --set paths.index=data/indexes/benchmark-turkish.faiss --set audio.prefer_channel_separation=false --set audio.max_duration_seconds=25 --set embedding.provider=redimnet2 --set embedding.model=b2 --set search.backend=numpy --set search.metric=cosine benchmark --manifest data/manifests/test.csv
demo:
	$(PYTHON) -m speaker_recognition.cli.main --config config/base.yaml --set app.device=cpu --set vad.enabled=false --set embedding.provider=fake --set embedding.device=cpu --set embedding.min_segment_seconds=0.1 --set search.backend=numpy --set search.metric=cosine identify
rebuild-index:
	$(PYTHON) scripts/rebuild_index.py --config $(CONFIG)
clean:
	find . -type d \( -name __pycache__ -o -name '*.egg-info' \) -prune -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache .mypy_cache .coverage coverage.xml htmlcov build dist
	rm -rf reports
# Profile one-liners (see docs/configuration-profiles.md):
# benchmark: --set app.mode=benchmark --set app.device=cpu --set embedding.provider=redimnet2 --set search.backend=numpy --set search.metric=cosine
# full: --set app.mode=full --set app.device=cuda --set diarization.enabled=true --set embedding.device=cuda
# redimnet2-windows: --set app.device=cpu --set embedding.provider=redimnet2 --set search.backend=numpy
# ser-benchmark: --set app.mode=emotion --set search.enabled=false --set embedding.provider=fake --set benchmark.models=emotion2vec_plus_base
docker-build:
	docker build --build-arg INSTALL_MODELS=$(INSTALL_MODELS) -t speaker-recognition-poc .
