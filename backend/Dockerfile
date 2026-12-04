# Backend image for Render (build context = repo root). Also serves the operator console at /console.

# ---- 1. build the operator console (Vite + React) ----
FROM node:22-slim AS console
WORKDIR /console
COPY console/package.json console/package-lock.json ./
RUN npm ci
COPY console/ ./
RUN npm run build

# ---- 2. Python backend ----
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

# Download the embedding model at build time so the first request is not slow.
RUN python -c "from fastembed import TextEmbedding; TextEmbedding(model_name='BAAI/bge-small-en-v1.5')"

COPY backend/app ./backend/app
COPY data ./data
# Embed the help articles now: doing it at startup needs more memory than a free server has.
RUN python -m app.rag.precompute
COPY --from=console /console/dist ./console/dist

# Factory mode: the app is built on start, not at import time.
CMD uvicorn app.main:create_app --factory --app-dir /app/backend --host 0.0.0.0 --port ${PORT:-8000}
