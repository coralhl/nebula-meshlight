"""Signed agent release manifest validation and storage helpers."""

import base64
import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_RELEASE_PUBLIC_KEY = "HbRVDlVZ2B9OCmNHy6tX8+QI8KR9787QUmgpoL7cEIE="
MANIFEST_SCHEMA = 1
MANIFEST_SCHEMA_WITH_GUI = 2
MANIFEST_SCHEMAS = (MANIFEST_SCHEMA, MANIFEST_SCHEMA_WITH_GUI)
VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
OS_RE = re.compile(r"^[a-z][a-z0-9_-]{1,15}$")
ARCH_RE = re.compile(r"^[a-z0-9_]{2,15}$")


class ManifestError(ValueError):
    """Raised when a release manifest or signature is invalid."""


def public_key_base64() -> str:
    return os.environ.get("NML_RELEASE_PUBLIC_KEY", DEFAULT_RELEASE_PUBLIC_KEY).strip()


def releases_dir() -> Path:
    raw = os.environ.get("NML_RELEASES_DIR")
    if raw:
        return Path(raw)
    return PROJECT_ROOT / "releases"


def manifest_sha256(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _validate_artifacts(
    artifacts: object,
    *,
    kind: str,
    seen_filenames: set[str],
    allow_empty: bool = False,
) -> list[dict]:
    if not isinstance(artifacts, list) or (not allow_empty and not artifacts):
        raise ManifestError(f"manifest must contain a non-empty {kind} list")
    seen_platforms: set[tuple[str, str]] = set()
    clean: list[dict] = []
    for item in artifacts:
        if not isinstance(item, dict):
            raise ManifestError("artifact entry must be an object")
        os_name = item.get("os")
        arch = item.get("arch")
        filename = item.get("filename")
        sha256 = item.get("sha256")
        size = item.get("size")
        if not isinstance(os_name, str) or not OS_RE.fullmatch(os_name):
            raise ManifestError("artifact os is invalid")
        if not isinstance(arch, str) or not ARCH_RE.fullmatch(arch):
            raise ManifestError("artifact arch is invalid")
        if not isinstance(filename, str) or not FILENAME_RE.fullmatch(filename):
            raise ManifestError("artifact filename is invalid")
        if not isinstance(sha256, str) or not SHA256_RE.fullmatch(sha256):
            raise ManifestError("artifact sha256 must be 64 lowercase hex characters")
        if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
            raise ManifestError("artifact size must be a positive integer")
        platform = (os_name, arch)
        if platform in seen_platforms:
            raise ManifestError(f"duplicate {kind} platform: {os_name}/{arch}")
        if filename in seen_filenames:
            raise ManifestError(f"duplicate artifact filename: {filename}")
        seen_platforms.add(platform)
        seen_filenames.add(filename)
        clean.append(
            {
                "os": os_name,
                "arch": arch,
                "filename": filename,
                "sha256": sha256,
                "size": size,
            }
        )
    return clean


def _validate_manifest(data: object) -> dict:
    if not isinstance(data, dict):
        raise ManifestError("manifest must be a JSON object")
    schema = data.get("schema")
    if schema not in MANIFEST_SCHEMAS:
        raise ManifestError(f"unsupported manifest schema: {schema!r}")
    version = data.get("version")
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        raise ManifestError("manifest version is invalid")
    published_at = data.get("published_at")
    if published_at is not None:
        if not isinstance(published_at, str):
            raise ManifestError("published_at must be a string")
        try:
            datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ManifestError("published_at is not a valid timestamp") from exc
    seen_filenames: set[str] = set()
    clean_artifacts = _validate_artifacts(
        data.get("artifacts"), kind="artifacts", seen_filenames=seen_filenames
    )
    clean_gui: list[dict] = []
    if schema == MANIFEST_SCHEMA_WITH_GUI:
        clean_gui = _validate_artifacts(
            data.get("gui_artifacts"),
            kind="gui_artifacts",
            seen_filenames=seen_filenames,
            allow_empty=True,
        )
    result = {
        "schema": schema,
        "version": version,
        "published_at": published_at,
        "artifacts": clean_artifacts,
    }
    if schema == MANIFEST_SCHEMA_WITH_GUI:
        result["gui_artifacts"] = clean_gui
    return result


def parse_manifest(raw: str) -> dict:
    try:
        data = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ManifestError("manifest is not valid JSON") from exc
    return _validate_manifest(data)


def verify_manifest_signature(
    raw: str, signature_b64: str, public_key_b64: str | None = None
) -> None:
    key_text = (public_key_b64 or public_key_base64()).strip()
    try:
        public_bytes = base64.b64decode(key_text, validate=True)
        signature = base64.b64decode(signature_b64.strip(), validate=True)
    except Exception as exc:  # noqa: BLE001
        raise ManifestError("invalid release public key or signature encoding") from exc
    if len(public_bytes) != 32:
        raise ManifestError("release public key must be 32 bytes")
    if len(signature) != 64:
        raise ManifestError("release signature must be 64 bytes")
    try:
        Ed25519PublicKey.from_public_bytes(public_bytes).verify(
            signature, raw.encode("utf-8")
        )
    except InvalidSignature as exc:
        raise ManifestError("release manifest signature is invalid") from exc


def artifact_path(version: str, filename: str) -> Path:
    if not VERSION_RE.fullmatch(version):
        raise ManifestError("invalid release version")
    if not FILENAME_RE.fullmatch(filename):
        raise ManifestError("invalid artifact filename")
    root = releases_dir().resolve()
    path = (root / version / filename).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ManifestError("artifact path escapes releases directory") from exc
    return path


def verify_release_files(manifest: dict) -> None:
    version = manifest["version"]
    for artifact in [*manifest["artifacts"], *manifest.get("gui_artifacts", [])]:
        path = artifact_path(version, artifact["filename"])
        if not path.is_file():
            raise ManifestError(
                f"artifact file is missing: {version}/{artifact['filename']}"
            )
        size = path.stat().st_size
        if size != artifact["size"]:
            raise ManifestError(
                f"artifact size mismatch for {artifact['filename']}: {size} != {artifact['size']}"
            )
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != artifact["sha256"]:
            raise ManifestError(
                f"artifact sha256 mismatch for {artifact['filename']}"
            )


def validate_release(manifest_raw: str, signature_b64: str) -> dict:
    manifest = parse_manifest(manifest_raw)
    verify_manifest_signature(manifest_raw, signature_b64)
    verify_release_files(manifest)
    return manifest


def scan_release_directory() -> tuple[list[tuple[str, str, str]], list[str]]:
    """Return (manifest_raw, signature, directory_name) entries and errors."""
    root = releases_dir()
    entries: list[tuple[str, str, str]] = []
    errors: list[str] = []
    if not root.is_dir():
        return entries, errors
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        manifest_path = child / "manifest.json"
        signature_path = child / "manifest.json.signature"
        if not signature_path.is_file():
            alt = child / "manifest.json.sig"
            if alt.is_file():
                signature_path = alt
        if not manifest_path.is_file() or not signature_path.is_file():
            errors.append(f"{child.name}: manifest.json or signature is missing")
            continue
        try:
            raw = manifest_path.read_text(encoding="utf-8")
            signature = signature_path.read_text(encoding="utf-8").strip()
            manifest = validate_release(raw, signature)
            if child.name != manifest["version"]:
                raise ManifestError(
                    f"directory name {child.name} does not match version {manifest['version']}"
                )
            entries.append((raw, signature, child.name))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{child.name}: {exc}")
    return entries, errors


def artifact_for_platform(manifest: dict, os_name: str | None, arch: str | None) -> dict | None:
    if not os_name or not arch:
        return None
    for artifact in manifest.get("artifacts", []):
        if artifact.get("os") == os_name and artifact.get("arch") == arch:
            return artifact
    return None


def gui_artifact_for_platform(manifest: dict, os_name: str | None, arch: str | None) -> dict | None:
    if not os_name or not arch:
        return None
    for artifact in manifest.get("gui_artifacts", []):
        if artifact.get("os") == os_name and artifact.get("arch") == arch:
            return artifact
    return None


def build_update_info(
    *, release_id: int, version: str, manifest_raw: str, signature: str,
    manifest: dict, os_name: str | None, arch: str | None,
) -> dict | None:
    artifact = artifact_for_platform(manifest, os_name, arch)
    if artifact is None:
        return None
    return {
        "version": version,
        "sha256": artifact["sha256"],
        "size": artifact["size"],
        "download_url": f"/downloads/releases/{version}/{artifact['filename']}",
        "manifest": manifest_raw,
        "manifest_signature": signature,
        "release_id": release_id,
    }
