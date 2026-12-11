# ── Stage 1: build the browser client (web/ → web/dist) ──────────────────────
FROM node:22-slim AS web
WORKDIR /src
# web/public/assets is a symlink to ../../assets, so the card art comes along
COPY assets ./assets
COPY web/package.json web/package-lock.json ./web/
RUN cd web && npm ci --no-audit --no-fund
COPY web ./web
# Where the page opens its WebSocket. Empty (the default) means <page host>:5551,
# which suits local and LAN runs. CI builds the production image with
# --build-arg VITE_WS_URL=/ws so the page uses wss://<host>/ws behind nginx.
ARG VITE_WS_URL=
RUN cd web && VITE_WS_URL="$VITE_WS_URL" npm run build

# ── Stage 2: the game server (TCP 5550, WebSocket 5551, web page 8080) ───────
FROM python:3.12-slim

ARG DEBIAN_FRONTEND=noninteractive
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV SDL_VIDEODRIVER=dummy
ENV PYGAME_HIDE_SUPPORT_PROMPT=1
# Log to stdout only; Docker keeps and rotates it. Set LOG_PATH / LOG_DIR to a
# path to also write log files.
ENV LOG_PATH=-
ENV LOG_DIR=-
ENV SERVE_WEB=1

WORKDIR /app

# Install system dependencies required for pygame and building Python wheels
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       build-essential \
       gcc \
       libsdl2-dev \
       libsdl2-image-dev \
       libsdl2-mixer-dev \
       libsdl2-ttf-dev \
       libportmidi-dev \
       libfreetype6-dev \
       libavformat-dev \
       libavcodec-dev \
       libswscale-dev \
       libjpeg-dev \
       libpng-dev \
       ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Upgrade pip and install Python dependencies
COPY requirements.txt /app/requirements.txt
RUN pip install --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Create a non-root user early so we can chown files to it and leave the runtime as non-root
RUN useradd --create-home appuser || true

# Copy project files, then the built web client from stage 1
COPY . /app
COPY --from=web /src/web/dist /app/web/dist

# The non-root user owns /app, so file logging still works if LOG_PATH is set
RUN chown -R appuser:appuser /app

# Reported to flightstats as the app version; CI passes the short commit sha
ARG APP_VERSION=
ENV APP_VERSION=${APP_VERSION}

# TCP clients (pygame, Agent.py), browser WebSocket, web page
EXPOSE 5550 5551 8080

# Use a non-root user for safety
USER appuser

# Default command
CMD ["python3", "Server.py"]
