# Stage 1: Build React + Vite frontend
FROM node:22-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python FastAPI backend + OCR + Indic fonts
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production

WORKDIR /app

# Install Tesseract OCR (English, Hindi, Telugu, Bengali, Assamese) and Noto Indic fonts
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-hin \
    tesseract-ocr-tel \
    tesseract-ocr-ben \
    tesseract-ocr-asm \
    fonts-noto-core \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --upgrade pip \
    && pip install -r backend/requirements.txt psycopg2-binary

# Copy backend source (includes offline Hunspell .dic wordlists in backend/app/data/dicts)
COPY backend/ ./backend/

# Copy compiled frontend static bundle
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

# Ensure persistent directories exist (mount a Render Disk here in production if needed)
RUN mkdir -p /app/backend/data /app/backend/storage

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port ${PORT:-8000}"]
