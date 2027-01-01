#!/usr/bin/env python3
"""Build and sign the Ed25519 manifest for an agent release."""

import argparse
import base64
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$")
ARTIFACT_RE = re.compile(
    r"^nebula-agent-(linux|windows|darwin)-(amd64|arm64|386|arm)(?:\.exe)?$"
)
GUI_ARTIFACT_RE = re.compile(
    r"^nebula-agent-gui-(linux|windows|darwin)-(amd64|arm64|386|arm)(?:\.exe)?$"
)


def load_private_key(key_file: str | None) -> Ed25519PrivateKey:
    if key_file:
        raw_text = Path(key_file).read_text(encoding="utf-8").strip()
    else:
        raw_text = os.environ.get("RELEASE_SIGNING_KEY", "").strip()
    if not raw_text:
        raise SystemExit(
            "Signing key is missing: pass --key-file or set RELEASE_SIGNING_KEY"
        )
    try:
        seed = base64.b64decode(raw_text, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise SystemExit("Signing key must be base64-encoded raw Ed25519 seed") from exc
    if len(seed) != 32:
        raise SystemExit("Signing key must decode to 32 bytes")
    return Ed25519PrivateKey.from_private_bytes(seed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="Release version, for example 0.8.0")
    parser.add_argument("--dist", default="dist", help="Directory with built artifacts")
    parser.add_argument("--key-file", help="File with base64 Ed25519 seed (default: RELEASE_SIGNING_KEY)")
    parser.add_argument("--published-at", help="ISO-8601 publication timestamp")
    parser.add_argument("--output-dir", help="Directory for manifest files (default: --dist)")
    args = parser.parse_args()

    if not VERSION_RE.fullmatch(args.version):
        raise SystemExit(f"Invalid release version: {args.version}")
    dist = Path(args.dist)
    if not dist.is_dir():
        raise SystemExit(f"Dist directory not found: {dist}")
    output_dir = Path(args.output_dir) if args.output_dir else dist
    output_dir.mkdir(parents=True, exist_ok=True)

    artifacts = []
    gui_artifacts = []
    for path in sorted(dist.iterdir()):
        if not path.is_file():
            continue
        match = ARTIFACT_RE.fullmatch(path.name)
        gui_match = GUI_ARTIFACT_RE.fullmatch(path.name)
        if not match and not gui_match:
            continue
        chosen = match or gui_match
        os_name, arch = chosen.group(1), chosen.group(2)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        entry = {
            "os": os_name,
            "arch": arch,
            "filename": path.name,
            "sha256": digest,
            "size": path.stat().st_size,
        }
        if gui_match:
            gui_artifacts.append(entry)
        else:
            artifacts.append(entry)
    if not artifacts:
        raise SystemExit(f"No nebula-agent-* artifacts found in {dist}")

    private = load_private_key(args.key_file)
    published_at = args.published_at or os.environ.get("RELEASE_PUBLISHED_AT")
    if not published_at:
        published_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest = {
        "schema": 2 if gui_artifacts else 1,
        "version": args.version,
        "published_at": published_at,
        "artifacts": artifacts,
    }
    if gui_artifacts:
        manifest["gui_artifacts"] = gui_artifacts
    raw = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    signature = base64.b64encode(private.sign(raw)).decode("ascii")
    manifest_path = output_dir / "manifest.json"
    signature_path = output_dir / "manifest.json.signature"
    manifest_path.write_bytes(raw)
    signature_path.write_text(signature + "\n", encoding="utf-8")
    print(
        f"Signed manifest for {args.version}: {len(artifacts)} artifact(s), "
        f"{len(gui_artifacts)} GUI artifact(s)"
    )
    print(f"manifest sha256: {hashlib.sha256(raw).hexdigest()}")
    print(f"wrote {manifest_path} and {signature_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
