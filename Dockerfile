# syntax=docker/dockerfile:1

FROM --platform=$BUILDPLATFORM node:22-alpine AS web-builder
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM --platform=$BUILDPLATFORM golang:1.24-alpine AS agent-builder
WORKDIR /src
COPY agent/ ./
ARG TARGETOS=linux
ARG TARGETARCH=amd64
RUN CGO_ENABLED=0 GOOS=${TARGETOS} GOARCH=${TARGETARCH} \
    go build -trimpath -ldflags="-s -w" -o /out/nebula-agent ./cmd/nebula-agent

FROM --platform=$BUILDPLATFORM alpine:3.22 AS nebula-downloader
ARG NEBULA_VERSION=1.12.0
ARG TARGETARCH=amd64
RUN apk add --no-cache curl tar \
    && curl -fsSL -o /tmp/nebula.tar.gz \
       "https://github.com/slackhq/nebula/releases/download/v${NEBULA_VERSION}/nebula-linux-${TARGETARCH}.tar.gz" \
    && mkdir -p /out \
    && tar -xzf /tmp/nebula.tar.gz -C /out nebula nebula-cert

FROM python:3.14-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    NEBULA_BIN=/app/bin/nebula \
    NEBULA_CERT_BIN=/app/bin/nebula-cert

WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY agent/systemd ./agent/systemd
COPY --from=nebula-downloader /out/nebula /out/nebula-cert ./bin/
COPY --from=agent-builder /out/nebula-agent ./bin/nebula-agent
COPY --from=web-builder /web/dist ./frontend/dist
COPY deploy/docker-entrypoint.sh /usr/local/bin/nebula-meshlight-entrypoint

RUN chmod +x /usr/local/bin/nebula-meshlight-entrypoint \
    bin/nebula bin/nebula-cert bin/nebula-agent \
    && useradd --create-home --uid 1000 nebula \
    && mkdir -p /app/releases \
    && chown -R nebula:nebula /app

USER nebula
EXPOSE 8300
HEALTHCHECK --interval=10s --timeout=5s --retries=10 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8300/api/setup/status', timeout=3)"
WORKDIR /app/backend
ENTRYPOINT ["nebula-meshlight-entrypoint"]
