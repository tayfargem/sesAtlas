ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim AS runtime
ARG INSTALL_MODELS=false

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SPEAKER_CONFIG=/app/config/application-docker.yaml

RUN apt-get update && apt-get install -y --no-install-recommends libsndfile1 ffmpeg git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY config ./config
COPY scripts/download_models.py ./scripts/download_models.py
RUN python -m pip install --no-cache-dir ".[faiss,vad,diarization,redimnet2,ser]"

RUN mkdir -p /models /data/database /data/indexes \
    && if [ "$INSTALL_MODELS" = "true" ]; then \
         python scripts/download_models.py redimnet2 --models-dir /models \
         && python scripts/download_models.py emotion2vec_plus_base --models-dir /models; \
       fi \
    && chown -R appuser:appuser /app /models /data
USER appuser
VOLUME ["/models", "/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"
CMD ["python", "-m", "uvicorn", "speaker_recognition.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
