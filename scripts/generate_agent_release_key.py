#!/usr/bin/env python3
"""Generate an Ed25519 release signing key; print only the public key."""

import argparse
import base64
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        default=str(Path.home() / ".config" / "nebula-meshlight" / "release-signing-ed25519.key"),
        help="Private key file (stored as base64 raw seed, mode 0600)",
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing key")
    args = parser.parse_args()
    output = Path(args.output).expanduser()
    if output.exists() and not args.force:
        raise SystemExit(f"Key already exists: {output} (use --force to overwrite)")
    output.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(output.parent, 0o700)
    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(base64.b64encode(seed).decode("ascii") + "\n")
    os.chmod(output, 0o600)
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    print(f"Private key: {output}")
    print(f"Public key (embed in agent/backend): {base64.b64encode(public).decode('ascii')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
