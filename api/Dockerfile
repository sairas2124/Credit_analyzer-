# API image: multi-stage, pinned base, non-root, read-only model bundle mounted by version (docker-compose.yml).
# Base images are pinned by tag and digest (see DECISIONS.md, 2026-12-19).
ARG PYTHON_IMAGE=python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2

FROM ${PYTHON_IMAGE} AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /build
COPY requirements.txt .
RUN pip wheel --wheel-dir /wheels -r requirements.txt

FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 \
    MPLCONFIGDIR=/tmp/mpl MODEL_VERSION=v1.0.0 DECISION_DB=/app/var/decisions.sqlite API_LOG_FILE=/app/var/api.log
# libgomp1: OpenMP runtime needed by xgboost / lightgbm on Linux
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home /app --shell /usr/sbin/nologin app
COPY --from=build /wheels /wheels
RUN pip install --no-index /wheels/*.whl && rm -rf /wheels
WORKDIR /app
# code, settings and the saved reports the API serves (aggregate files only); no data/, no development models
COPY --chown=root:root configs/ configs/
COPY --chown=root:root src/ src/
COPY --chown=root:root api/ api/
COPY --chown=root:root reports/ reports/
COPY --chown=root:root models/model_registry.json models/model_registry.json
RUN mkdir -p /app/var /app/models/bundles && chown app:app /app/var
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=6 \
  CMD python -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
