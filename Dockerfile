FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin appuser

COPY pyproject.toml README.md ./
COPY app ./app
COPY scripts ./scripts
COPY data/sample ./data/sample
COPY models ./models

RUN pip install --upgrade pip \
    && pip install . \
    && chmod +x scripts/*.sh \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD bash scripts/healthcheck.sh http://127.0.0.1:8000/health

ENTRYPOINT ["bash", "scripts/docker-entrypoint.sh"]
