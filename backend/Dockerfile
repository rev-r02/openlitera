FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app

RUN pip install --upgrade pip && pip install ".[redis]"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"

# WEB_CONCURRENCY — число процессов uvicorn. По умолчанию 1: инлайновый
# InMemoryJobStore харвестинга живёт в одном процессе, поэтому для корректной
# работы /harvest/jobs в одном контейнере держим 1 воркер. Для горизонтали
# нагрузки (критерий ≥100 RPS) масштабировать репликами контейнера.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers \"${WEB_CONCURRENCY:-1}\""]
