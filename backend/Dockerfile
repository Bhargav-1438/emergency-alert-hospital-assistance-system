# Production Dockerfile for CSP Emergency Response Backend
# Single-worker Uvicorn is MANDATORY: the in-process WebSocket ConnectionManager
# and asyncio escalation watchdog are process-local (no Redis in prototype).

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install runtime dependencies from pyproject.toml
COPY pyproject.toml ./
COPY app ./app
COPY alembic.ini ./
COPY alembic ./alembic

RUN pip install --upgrade pip && pip install .

# Railway / Render inject PORT; default to 8000 if unset.
# --workers 1 enforces a single process so WS rooms and watchdog_loop stay unified.
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
