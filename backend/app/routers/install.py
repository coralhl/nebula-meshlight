"""Peer installation script and binary downloads."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.utils import release_manifest

router = APIRouter()

PROJECT_ROOT = Path(__file__).resolve().parents[3]

ARTIFACTS = {
    "nebula": PROJECT_ROOT / "bin" / "nebula",
    "nebula-cert": PROJECT_ROOT / "bin" / "nebula-cert",
    "nebula-agent": PROJECT_ROOT / "bin" / "nebula-agent",
    "nebula.service": PROJECT_ROOT / "agent" / "systemd" / "nebula.service",
    "nebula-agent.service": (
        PROJECT_ROOT / "agent" / "systemd" / "nebula-agent.service"
    ),
}

INSTALL_SCRIPT = r"""#!/usr/bin/env bash
set -euo pipefail

MANAGEMENT=""
SETUP_KEY=""
NAME=""
HOSTNAME_ARG=""
SERVICE_MODE="systemd"
DOWNLOAD_BASE=""

usage() {
  cat >&2 <<'EOF'
Usage: install.sh --management <url> --setup-key <key> --name <peer-name> [options]

Options:
  --management URL      control plane URL (required)
  --setup-key KEY       setup key (required)
  --name NAME           peer name (required)
  --hostname HOST       hostname to register (defaults to --name)
  --service-mode MODE   systemd (default) or direct
  --download-base URL   override artifact base URL (default: <management>/downloads)
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --management) MANAGEMENT="${2:-}"; shift 2 ;;
    --setup-key) SETUP_KEY="${2:-}"; shift 2 ;;
    --name) NAME="${2:-}"; shift 2 ;;
    --hostname) HOSTNAME_ARG="${2:-}"; shift 2 ;;
    --service-mode) SERVICE_MODE="${2:-}"; shift 2 ;;
    --download-base) DOWNLOAD_BASE="${2:-}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage; exit 1 ;;
  esac
done

if [ -z "$MANAGEMENT" ] || [ -z "$SETUP_KEY" ] || [ -z "$NAME" ]; then
  usage
  exit 1
fi
if [ "$(id -u)" -ne 0 ]; then
  echo "Run this script as root (sudo)" >&2
  exit 1
fi
case "$(uname -m)" in
  x86_64|amd64) ;;
  *) echo "Only linux-amd64 binaries are available in this package" >&2; exit 1 ;;
esac
if ! command -v curl >/dev/null 2>&1; then
  echo "curl is required" >&2
  exit 1
fi

BASE="${DOWNLOAD_BASE:-${MANAGEMENT%/}/downloads}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "Downloading binaries from ${BASE}..."
for file in nebula nebula-cert nebula-agent; do
  curl -fsSL "${BASE}/${file}" -o "${TMP}/${file}"
  chmod 755 "${TMP}/${file}"
done
for unit in nebula.service nebula-agent.service; do
  curl -fsSL "${BASE}/${unit}" -o "${TMP}/${unit}"
done

install -Dm755 "${TMP}/nebula" /usr/local/bin/nebula
install -Dm755 "${TMP}/nebula-cert" /usr/local/bin/nebula-cert
install -Dm755 "${TMP}/nebula-agent" /usr/local/bin/nebula-agent
install -Dm644 "${TMP}/nebula.service" /etc/systemd/system/nebula.service
install -Dm644 "${TMP}/nebula-agent.service" /etc/systemd/system/nebula-agent.service
systemctl daemon-reload

if [ ! -e /dev/net/tun ]; then
  echo "WARNING: /dev/net/tun is missing. Nebula needs TUN; pass it into the container/VM." >&2
fi

/usr/local/bin/nebula-agent enroll \
  --management "$MANAGEMENT" \
  --setup-key "$SETUP_KEY" \
  --name "$NAME" \
  --hostname "${HOSTNAME_ARG:-$NAME}" \
  --nebula-bin /usr/local/bin/nebula \
  --nebula-cert-bin /usr/local/bin/nebula-cert \
  --service-mode "$SERVICE_MODE"

systemctl enable --now nebula-agent
echo "nebula-agent installed and started for peer ${NAME}"
"""


UPDATE_AGENT_SCRIPT = r"""#!/usr/bin/env bash
set -euo pipefail

BASE=""
SHA256=""
while [ $# -gt 0 ]; do
  case "$1" in
    --download-base) BASE="${2:-}"; shift 2 ;;
    --sha256) SHA256="${2:-}"; shift 2 ;;
    -h|--help)
      echo "Usage: update-agent.sh --download-base <url> [--sha256 <hash>]" >&2
      exit 0
      ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [ -z "$BASE" ]; then
  echo "Usage: update-agent.sh --download-base <url> [--sha256 <hash>]" >&2
  exit 1
fi
if [ "$(id -u)" -ne 0 ]; then
  echo "Run this script as root (sudo)" >&2
  exit 1
fi
if ! command -v curl >/dev/null 2>&1; then
  echo "curl is required" >&2
  exit 1
fi

case "$(uname -m)" in
  x86_64|amd64) ;;
  *) echo "Only linux-amd64 binaries are available" >&2; exit 1 ;;
esac

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
curl -fsSL "${BASE%/}/nebula-agent" -o "${TMP}/nebula-agent"

if [ -n "$SHA256" ]; then
  echo "${SHA256}  ${TMP}/nebula-agent" | sha256sum -c - >/dev/null || {
    echo "SHA-256 mismatch for nebula-agent" >&2
    exit 1
  }
fi

install -Dm755 "${TMP}/nebula-agent" /usr/local/bin/nebula-agent
if command -v systemctl >/dev/null 2>&1 && systemctl cat nebula-agent.service >/dev/null 2>&1; then
  systemctl restart nebula-agent
else
  echo "systemd unit nebula-agent.service not found; restart the agent manually" >&2
fi
echo "nebula-agent updated"
"""


@router.get("/install.sh", response_class=PlainTextResponse)
def install_script() -> PlainTextResponse:
    return PlainTextResponse(
        INSTALL_SCRIPT,
        media_type="text/x-shellscript",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/update-agent.sh", response_class=PlainTextResponse)
def update_agent_script() -> PlainTextResponse:
    return PlainTextResponse(
        UPDATE_AGENT_SCRIPT,
        media_type="text/x-shellscript",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/downloads/releases/{version}/{filename}")
def download_release_artifact(
    version: str,
    filename: str,
    db: Session = Depends(get_db),
) -> FileResponse:
    release = (
        db.query(models.AgentRelease)
        .filter(models.AgentRelease.version == version)
        .first()
    )
    if not release:
        raise HTTPException(status_code=404, detail="Release not found")
    try:
        manifest = release_manifest.parse_manifest(release.manifest)
        if not any(
            item["filename"] == filename for item in manifest["artifacts"]
        ):
            raise HTTPException(status_code=404, detail="Artifact not found")
        path = release_manifest.artifact_path(version, filename)
    except release_manifest.ManifestError as exc:
        raise HTTPException(status_code=404, detail="Artifact not found") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Artifact not found")
    return FileResponse(
        path,
        filename=filename,
        media_type="application/octet-stream",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/downloads/{artifact}")
def download_artifact(artifact: str) -> FileResponse:
    path = ARTIFACTS.get(artifact)
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="Artifact not found")
    media_type = (
        "text/plain; charset=utf-8"
        if artifact.endswith(".service")
        else "application/octet-stream"
    )
    return FileResponse(path, filename=artifact, media_type=media_type)
