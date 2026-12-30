#!/bin/sh
# Install Nebula binaries and systemd units. Run as root.
set -eu

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SRC_DIR="$ROOT_DIR/.."

install -Dm755 "$SRC_DIR/bin/nebula-agent" /usr/local/bin/nebula-agent
install -Dm755 "$SRC_DIR/bin/nebula" /usr/local/bin/nebula
install -Dm755 "$SRC_DIR/bin/nebula-cert" /usr/local/bin/nebula-cert
install -Dm644 "$ROOT_DIR/systemd/nebula.service" /etc/systemd/system/nebula.service
install -Dm644 "$ROOT_DIR/systemd/nebula-agent.service" /etc/systemd/system/nebula-agent.service

systemctl daemon-reload
echo "Installed. Enroll and start:"
echo "  nebula-agent enroll --management https://control:8300 --setup-key <key> --name <peer>"
echo "  systemctl enable --now nebula-agent"
