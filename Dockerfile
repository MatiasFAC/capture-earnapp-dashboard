# syntax=docker/dockerfile:1
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY app/requirements.txt /app/requirements.txt

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libnss3 \
        libatk-bridge2.0-0 \
        libxkbcommon0 \
        libgtk-3-0 \
        libdrm2 \
        libgbm1 \
        libasound2 \
        fonts-liberation \
        libcurl4 \
        libxcomposite1 \
        libxdamage1 \
        libxfixes3 \
        libxrandr2 \
        ca-certificates \
        wget \
    && pip install --upgrade pip \
    && pip install -r requirements.txt \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

COPY app/capture_dashboard.py /app/capture_dashboard.py
COPY app/api.py /app/api.py

RUN mkdir -p /app/state /app/output

ENV STATE_PATH=/app/state/storage_state.json \
    OUTPUT_DIR=/app/output \
    CHANNEL=chromium \
    HEADLESS=true

VOLUME ["/app/state", "/app/output"]

EXPOSE 8000

CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]
