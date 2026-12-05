# Academic Prose Humanizer v2.0 — Minimal, Zero-Dependency Python 3.12 Container
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PROSE_HUMANIZER_DB_PATH=/data/history.db

# Optional build arg: set INSTALL_EXTRAS="[pdf]" to bundle PyMuPDF for Turnitin PDF ingestion
ARG INSTALL_EXTRAS=""

WORKDIR /app

# Create non-root user for safe container execution
RUN groupadd --system appuser && useradd --system --gid appuser --create-home appuser

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY examples ./examples

RUN pip install --no-cache-dir ".${INSTALL_EXTRAS}" \
    && mkdir -p /data \
    && chown -R appuser:appuser /app /data

USER appuser

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=3)" || exit 1

# Bind to 0.0.0.0 inside the container so Docker port mapping (-p 127.0.0.1:8765:8765) works cleanly.
CMD ["prose-humanize", "serve", "--host", "0.0.0.0", "--port", "8765", "--db", "/data/history.db"]
