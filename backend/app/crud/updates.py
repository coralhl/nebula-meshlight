"""Binary version detection and update checks."""

import hashlib
import json
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from sqlalchemy.orm import Session

from app import models
from app.utils import nebula as nebula_utils

PROJECT_ROOT = Path(__file__).resolve().parents[3]
AGENT_BIN = PROJECT_ROOT / "bin" / "nebula-agent"
VERSION_RE = re.compile(r"(\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?)")
GITHUB_LATEST_URL = "https://api.github.com/repos/slackhq/nebula/releases/latest"
GITHUB_CACHE_TTL_SECONDS = 300
INSTANCE_VERSIONS_TTL_SECONDS = 60
_github_cache_lock = threading.Lock()
_github_cache: dict[str, object] = {"at": 0.0, "value": (None, None)}
_versions_cache_lock = threading.Lock()
_versions_cache: dict[str, object] = {"at": 0.0, "value": None}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run_version(path: Path, args: list[str]) -> str | None:
    if not path.is_file():
        return None
    try:
        proc = subprocess.run(
            [str(path), *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    output = f"{proc.stdout}\n{proc.stderr}"
    match = VERSION_RE.search(output)
    return match.group(1) if match else None


def _binary_info(path: Path, version_args: list[str], name: str) -> dict:
    path_obj = Path(path)
    if not path_obj.is_file():
        return {
            "name": name,
            "installed": None,
            "sha256": None,
            "size": None,
            "path": str(path_obj),
        }
    return {
        "name": name,
        "installed": _run_version(path_obj, version_args),
        "sha256": _sha256(path_obj),
        "size": path_obj.stat().st_size,
        "path": str(path_obj),
    }


def parse_version(value: str | None) -> tuple[int, ...] | None:
    if not value:
        return None
    cleaned = value.strip().lstrip("vV")
    match = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?", cleaned)
    if not match:
        return None
    return tuple(int(part or 0) for part in match.groups())


def is_newer(latest: str | None, current: str | None) -> bool:
    latest_parts = parse_version(latest)
    current_parts = parse_version(current)
    if latest_parts is None or current_parts is None:
        return False
    return latest_parts > current_parts


def _fetch_latest_nebula_release_uncached() -> tuple[str | None, str | None]:
    if not shutil.which("curl") and not GITHUB_LATEST_URL:
        return None, "update check is not configured"
    try:
        request = urllib.request.Request(
            GITHUB_LATEST_URL,
            headers={"User-Agent": "nebula-meshlight-update-check"},
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        tag = payload.get("tag_name")
        if not tag:
            return None, "GitHub response has no tag_name"
        return tag.lstrip("vV"), None
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


def fetch_latest_nebula_release() -> tuple[str | None, str | None]:
    """Return cached (latest_version, error) from GitHub releases."""
    now = time.monotonic()
    with _github_cache_lock:
        cached_at = float(_github_cache["at"])
        if cached_at and now - cached_at < GITHUB_CACHE_TTL_SECONDS:
            return _github_cache["value"]  # type: ignore[return-value]
    value = _fetch_latest_nebula_release_uncached()
    with _github_cache_lock:
        _github_cache["at"] = time.monotonic()
        _github_cache["value"] = value
    return value


def get_agent_binary_info() -> dict:
    return _binary_info(AGENT_BIN, ["version"], "nebula-agent")


def _base_instance_versions() -> dict:
    now = time.monotonic()
    with _versions_cache_lock:
        cached_at = float(_versions_cache["at"])
        if cached_at and now - cached_at < INSTANCE_VERSIONS_TTL_SECONDS:
            return _versions_cache["value"]  # type: ignore[return-value]
    nebula = _binary_info(
        Path(nebula_utils.NEBULA_BIN), ["-version"], "nebula"
    )
    latest_nebula, _ = fetch_latest_nebula_release()
    nebula_installed = nebula.get("installed")
    agent_latest = get_agent_binary_info().get("installed")
    value = {
        "nebula_installed": nebula_installed,
        "nebula_latest": latest_nebula,
        "nebula_update_available": is_newer(latest_nebula, nebula_installed),
        "agent_latest": agent_latest,
    }
    with _versions_cache_lock:
        _versions_cache["at"] = time.monotonic()
        _versions_cache["value"] = value
    return value


def latest_registered_agent_version(db: Session) -> str | None:
    versions = (
        db.query(models.AgentRelease.version)
        .filter(models.AgentRelease.purged_at.is_(None))
        .all()
    )
    latest: str | None = None
    for (version,) in versions:
        if latest is None or is_newer(version, latest):
            latest = version
    return latest


def get_instance_versions(
    peer_agent_version: str | None, agent_latest: str | None = None
) -> dict:
    base = dict(_base_instance_versions())
    agent_installed = peer_agent_version
    if agent_latest:
        base["agent_latest"] = agent_latest
    agent_latest = base.pop("agent_latest")
    agent_update = is_newer(agent_latest, agent_installed)
    if not agent_installed or not agent_latest:
        peer_status = "unknown"
    elif agent_update:
        peer_status = "outdated"
    else:
        peer_status = "up_to_date"
    return {
        **base,
        "agent_installed": agent_installed,
        "agent_latest": agent_latest,
        "agent_update_available": agent_update,
        "peer_status": peer_status,
    }


def get_updates(db: Session, network_id: int | None = None) -> dict:
    nebula = _binary_info(
        Path(nebula_utils.NEBULA_BIN), ["-version"], "nebula"
    )
    cert = _binary_info(
        Path(nebula_utils.NEBULA_CERT_BIN), ["-version"], "nebula-cert"
    )
    agent = get_agent_binary_info()
    latest_nebula, github_error = fetch_latest_nebula_release()

    for info in (nebula, cert):
        info["latest"] = latest_nebula
        info["update_available"] = is_newer(
            latest_nebula, info.get("installed")
        )
    latest_agent = latest_registered_agent_version(db) or agent.get("installed")
    agent["latest"] = latest_agent
    agent["update_available"] = is_newer(latest_agent, agent.get("installed"))
    agent["download_url"] = "/downloads/nebula-agent"

    peer_query = db.query(models.Node).filter(
        models.Node.status != "revoked"
    )
    if network_id is not None:
        peer_query = peer_query.filter(models.Node.network_id == network_id)
    peer_rows = peer_query.order_by(models.Node.id).all()

    peer_items = []
    counts = {"total": len(peer_rows), "up_to_date": 0, "outdated": 0, "unknown": 0}
    for peer in peer_rows:
        if not peer.agent_version or not latest_agent:
            peer_state = "unknown"
        elif is_newer(latest_agent, peer.agent_version):
            peer_state = "outdated"
        else:
            peer_state = "up_to_date"
        counts[peer_state] += 1
        peer_items.append(
            {
                "peer_id": peer.id,
                "name": peer.name,
                "ip": peer.ip,
                "network_id": peer.network_id,
                "agent_version": peer.agent_version,
                "os": peer.os,
                "arch": peer.arch,
                "os_version": peer.os_version,
                "kernel_version": peer.kernel_version,
                "status": peer_state,
            }
        )

    return {
        "nebula": {
            **nebula,
            "latest": latest_nebula,
            "update_available": is_newer(
                latest_nebula, nebula.get("installed")
            ),
            "release_url": (
                f"https://github.com/slackhq/nebula/releases/tag/v{latest_nebula}"
                if latest_nebula
                else None
            ),
        },
        "nebula_cert": {
            **cert,
            "latest": latest_nebula,
            "update_available": is_newer(
                latest_nebula, cert.get("installed")
            ),
        },
        "nebula_agent": agent,
        "peers": {**counts, "items": peer_items},
        "github_error": github_error,
    }
