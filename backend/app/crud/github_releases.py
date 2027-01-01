"""List and download signed agent releases from GitHub."""

import hashlib
import json
import os
import re
import secrets
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from sqlalchemy.orm import Session

from app import models
from app.crud.rollouts import register_release
from app.errors import ApiError
from app.schemas import updates as update_schemas
from app.utils import release_manifest

DEFAULT_GITHUB_REPO = "coralhl/nebula-meshlight"
GITHUB_API = "https://api.github.com"
MANIFEST_FILENAME = "manifest.json"
SIGNATURE_FILENAME = "manifest.json.signature"
WINDOWS_BUNDLE_FILENAME = "nebula-meshlight-agent-windows-amd64.zip"
TAG_RE = re.compile(r"^v?[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$")
MAX_MANIFEST_BYTES = 1_000_000
MAX_SIGNATURE_BYTES = 16_384
MAX_ASSET_BYTES = 512 * 1024 * 1024
API_TIMEOUT_SECONDS = 20
DOWNLOAD_TIMEOUT_SECONDS = 120
ALLOWED_REDIRECT_SUFFIXES = (".githubusercontent.com",)


def _repo() -> str:
    return (os.environ.get("NML_GITHUB_REPO") or DEFAULT_GITHUB_REPO).strip()


def _token() -> str | None:
    value = (os.environ.get("NML_GITHUB_TOKEN") or "").strip()
    return value or None


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {
        "User-Agent": "nebula-meshlight-release-downloader",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = _token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if extra:
        headers.update(extra)
    return headers


def _api_url(path: str) -> str:
    return f"{GITHUB_API}/repos/{_repo()}{path}"


def _github_json(url: str) -> object:
    request = urllib.request.Request(url, headers=_headers())
    try:
        with urllib.request.urlopen(request, timeout=API_TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ApiError(404, "github_release_not_found", "GitHub release not found") from exc
        if exc.code in (403, 429):
            raise ApiError(
                502,
                "github_unavailable",
                "GitHub API rate limit or access error; try again later",
            ) from exc
        raise ApiError(502, "github_unavailable", f"GitHub API returned HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise ApiError(502, "github_unavailable", "GitHub API is unavailable") from exc


def _validate_asset_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    expected_prefix = f"/{_repo()}/releases/download/"
    if parsed.scheme != "https" or parsed.hostname != "github.com" or not parsed.path.startswith(expected_prefix):
        raise ApiError(502, "github_asset_url_invalid", "GitHub release asset URL is not allowed")


def _validate_redirect_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    allowed = host in {"github.com", "api.github.com"} or host.endswith(ALLOWED_REDIRECT_SUFFIXES)
    if parsed.scheme != "https" or not allowed:
        raise ApiError(502, "github_asset_url_invalid", "GitHub release asset URL is not allowed")


def _open_asset(url: str):
    _validate_asset_url(url)
    request = urllib.request.Request(url, headers=_headers({"Accept": "application/octet-stream"}))
    try:
        response = urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS)
    except urllib.error.HTTPError as exc:
        raise ApiError(
            502,
            "github_download_failed",
            f"GitHub asset download failed (HTTP {exc.code})",
        ) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ApiError(502, "github_download_failed", "GitHub asset download failed") from exc
    try:
        _validate_redirect_url(response.geturl() or url)
    except Exception:
        response.close()
        raise
    return response


def _download_bytes(url: str, max_bytes: int, label: str) -> bytes:
    with _open_asset(url) as response:
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ApiError(400, "github_asset_too_large", f"GitHub asset {label} is too large")
    return data


def _download_file(url: str, destination: Path, max_bytes: int, label: str) -> None:
    with _open_asset(url) as response, destination.open("wb") as handle:
        total = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ApiError(400, "github_asset_too_large", f"GitHub asset {label} is too large")
            handle.write(chunk)


def _release_assets(release: dict) -> dict[str, dict]:
    assets: dict[str, dict] = {}
    raw_assets = release.get("assets")
    if not isinstance(raw_assets, list):
        return assets
    for item in raw_assets:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        url = item.get("browser_download_url")
        if isinstance(name, str) and name and isinstance(url, str) and url:
            assets[name] = item
    return assets


def _asset_url(asset: dict, filename: str) -> str:
    url = asset.get("browser_download_url")
    if not isinstance(url, str) or not url:
        raise ApiError(502, "github_asset_missing", f"GitHub asset URL is missing for {filename}")
    _validate_asset_url(url)
    return url


def _verify_artifact(path: Path, artifact: dict) -> None:
    filename = artifact["filename"]
    if not path.is_file():
        raise ApiError(400, "github_asset_missing", f"Downloaded file is missing: {filename}")
    size = path.stat().st_size
    if size != artifact["size"]:
        raise ApiError(
            400,
            "github_asset_mismatch",
            f"Size mismatch for {filename}: expected {artifact['size']}, got {size}",
        )
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != artifact["sha256"]:
        raise ApiError(400, "github_asset_mismatch", f"SHA-256 mismatch for {filename}")


def list_github_releases(db: Session) -> list[update_schemas.GithubReleaseOut]:
    payload = _github_json(_api_url("/releases?per_page=30"))
    if not isinstance(payload, list):
        raise ApiError(502, "github_unavailable", "GitHub API returned an invalid release list")
    registered = {
        version
        for (version,) in db.query(models.AgentRelease.version)
        .filter(models.AgentRelease.purged_at.is_(None))
        .all()
    }
    root = release_manifest.releases_dir()
    result: list[update_schemas.GithubReleaseOut] = []
    for item in payload:
        if not isinstance(item, dict) or item.get("draft"):
            continue
        tag = item.get("tag_name")
        if not isinstance(tag, str):
            continue
        version = tag[1:] if tag[:1] in {"v", "V"} else tag
        if not release_manifest.VERSION_RE.fullmatch(version):
            continue
        assets = _release_assets(item)
        asset_names = sorted(assets)
        downloadable = MANIFEST_FILENAME in assets and SIGNATURE_FILENAME in assets
        downloaded = (root / version / MANIFEST_FILENAME).is_file()
        result.append(
            update_schemas.GithubReleaseOut(
                tag=tag,
                version=version,
                name=item.get("name") if isinstance(item.get("name"), str) else None,
                published_at=item.get("published_at") if isinstance(item.get("published_at"), str) else None,
                prerelease=bool(item.get("prerelease")),
                downloadable=downloadable,
                downloaded=downloaded,
                registered=version in registered,
                assets=asset_names,
            )
        )
    return result


def download_github_release(
    db: Session, tag: str, user: models.User
) -> tuple[models.AgentRelease, bool]:
    tag = tag.strip()
    if not TAG_RE.fullmatch(tag):
        raise ApiError(400, "invalid_release_tag", "Invalid release tag")
    version_from_tag = tag[1:] if tag[:1] in {"v", "V"} else tag
    release_data = _github_json(
        _api_url(f"/releases/tags/{urllib.parse.quote(tag, safe='')}")
    )
    if not isinstance(release_data, dict):
        raise ApiError(502, "github_unavailable", "GitHub API returned an invalid release")
    assets = _release_assets(release_data)
    for name in (MANIFEST_FILENAME, SIGNATURE_FILENAME):
        if name not in assets:
            raise ApiError(
                400,
                "github_release_unsigned",
                f"GitHub release {tag} has no {name}",
            )

    raw_bytes = _download_bytes(
        _asset_url(assets[MANIFEST_FILENAME], MANIFEST_FILENAME),
        MAX_MANIFEST_BYTES,
        MANIFEST_FILENAME,
    )
    sig_bytes = _download_bytes(
        _asset_url(assets[SIGNATURE_FILENAME], SIGNATURE_FILENAME),
        MAX_SIGNATURE_BYTES,
        SIGNATURE_FILENAME,
    )
    try:
        manifest_raw = raw_bytes.decode("utf-8")
        signature = sig_bytes.decode("utf-8").strip()
        manifest = release_manifest.parse_manifest(manifest_raw)
        release_manifest.verify_manifest_signature(manifest_raw, signature)
    except (UnicodeDecodeError, release_manifest.ManifestError) as exc:
        raise ApiError(400, "release_invalid", str(exc)) from exc

    version = manifest["version"]
    if version != version_from_tag:
        raise ApiError(
            400,
            "release_version_mismatch",
            f"Release tag {tag} does not match manifest version {version}",
        )
    artifact_names = [
        artifact["filename"]
        for artifact in [*manifest["artifacts"], *manifest.get("gui_artifacts", [])]
    ]
    missing = [name for name in artifact_names if name not in assets]
    if missing:
        raise ApiError(
            400,
            "github_asset_missing",
            f"GitHub release {tag} is missing assets: {', '.join(missing)}",
        )

    digest = release_manifest.manifest_sha256(manifest_raw)
    existing = (
        db.query(models.AgentRelease)
        .filter(models.AgentRelease.version == version)
        .first()
    )
    if existing and (
        existing.manifest_sha256 != digest or existing.signature != signature
    ):
        raise ApiError(
            409,
            "release_exists",
            f"Release {version} is already registered with different content",
        )

    root = release_manifest.releases_dir()
    target = root / version
    if target.exists():
        try:
            release_manifest.validate_release(manifest_raw, signature)
        except release_manifest.ManifestError as exc:
            raise ApiError(
                409,
                "release_dir_conflict",
                f"Release directory {version} already exists with different or invalid files",
            ) from exc
        return register_release(db, manifest_raw, signature, user)

    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ApiError(
            500,
            "releases_dir_not_writable",
            "Releases directory is not writable; enable write access for the app container",
        ) from exc

    tmp_dir = root / f".github-download-{version}-{secrets.token_hex(8)}"
    tmp_version = tmp_dir / version
    moved = False
    try:
        tmp_version.mkdir(parents=True)
        (tmp_version / MANIFEST_FILENAME).write_text(manifest_raw, encoding="utf-8")
        (tmp_version / SIGNATURE_FILENAME).write_text(signature + "\n", encoding="utf-8")
        for artifact in [*manifest["artifacts"], *manifest.get("gui_artifacts", [])]:
            filename = artifact["filename"]
            destination = tmp_version / filename
            _download_file(
                _asset_url(assets[filename], filename),
                destination,
                MAX_ASSET_BYTES,
                filename,
            )
            _verify_artifact(destination, artifact)
        if WINDOWS_BUNDLE_FILENAME in assets:
            _download_file(
                _asset_url(assets[WINDOWS_BUNDLE_FILENAME], WINDOWS_BUNDLE_FILENAME),
                tmp_version / WINDOWS_BUNDLE_FILENAME,
                MAX_ASSET_BYTES,
                WINDOWS_BUNDLE_FILENAME,
            )
        if target.exists():
            raise ApiError(
                409,
                "release_dir_conflict",
                f"Release directory {version} already exists",
            )
        tmp_version.rename(target)
        moved = True
    except PermissionError as exc:
        raise ApiError(
            500,
            "releases_dir_not_writable",
            "Releases directory is not writable; enable write access for the app container",
        ) from exc
    except ApiError:
        raise
    except OSError as exc:
        raise ApiError(
            500,
            "release_save_failed",
            f"Failed to save release files: {exc}",
        ) from exc
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    try:
        return register_release(db, manifest_raw, signature, user)
    except Exception:
        if moved:
            shutil.rmtree(target, ignore_errors=True)
        raise
