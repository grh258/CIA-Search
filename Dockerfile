# syntax=docker/dockerfile:1
# Multi-stage, slim, non-root. Targets: api | ingest | test
FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /build
COPY requirements.txt .
RUN pip install --prefix=/install -r requirements.txt

FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --uid 10001 --create-home appuser
COPY --from=builder /install /usr/local
WORKDIR /app
COPY src ./src
USER 10001

FROM base AS test
COPY tests ./tests
CMD ["pytest", "-q"]

FROM base AS ingest
CMD ["python", "-m", "src.ingest.pipeline"]

FROM base AS api
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
