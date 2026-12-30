#!/usr/bin/env python3
"""End-to-end test of the Go agent with real Nebula binaries.

Requires root, Linux network namespaces, /dev/net/tun, ip, nft, dig and nc.
Runs a control plane on 172.30.30.1:8312, three agents in netns (lighthouse,
web, db), checks policy allow/deny, lighthouse DNS and a subnet route.

Run from the project root:
    sudo .venv/bin/python backend/tests/e2e/agent_e2e.py
"""

import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

if os.geteuid() != 0:
    sys.exit("SKIP: run as root (network namespaces and /dev/net/tun are required)")
if not Path("/dev/net/tun").exists():
    sys.exit("SKIP: /dev/net/tun is not available on this host")
for binary in ("ip", "nft", "dig", "sysctl"):
    if not shutil.which(binary):
        sys.exit(f"SKIP: required binary not found: {binary}")

import httpx
from sqlalchemy import delete

from app import models
from app.database import SessionLocal
from app.utils.security import create_access_token

VENV = REPO_ROOT / ".venv"
UVICORN = VENV / "bin" / "uvicorn"
AGENT = REPO_ROOT / "bin" / "nebula-agent"
NEBULA = REPO_ROOT / "bin" / "nebula"
NEBULA_CERT = REPO_ROOT / "bin" / "nebula-cert"
API_PORT = 8312
HOST_IP = "172.30.30.1"
BRIDGE = "nbe2e-br"
NAMESPACES = {"lh": "nbe2e-lh", "web": "nbe2e-web", "db": "nbe2e-db"}
UNDERLAY = {
    "lh": "172.30.30.10",
    "web": "172.30.30.11",
    "db": "172.30.30.12",
}
RUN_ID = str(int(time.time()))


def run(cmd, *, check=True, **kwargs):
    result = subprocess.run(cmd, text=True, capture_output=True, **kwargs)
    if check and result.returncode != 0:
        raise RuntimeError(
            f"command failed ({result.returncode}): {' '.join(map(str, cmd))}\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
    return result


def ns_exec(name, args, **kwargs):
    return run(["ip", "netns", "exec", NAMESPACES[name], *args], **kwargs)


def wait_for(predicate, timeout, interval=0.5, description=""):
    deadline = time.time() + timeout
    last_error = None
    while time.time() < deadline:
        try:
            if predicate():
                return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
        time.sleep(interval)
    raise RuntimeError(f"timed out waiting for {description or 'condition'}: {last_error}")


def main():
    workdir = Path(tempfile.mkdtemp(prefix="nebula-e2e-"))
    old_forward = Path("/proc/sys/net/ipv4/ip_forward").read_text().strip()
    uvicorn_proc = None
    agent_procs = []
    logs = []
    cleanup_state = {"user_id": None, "ca_id": None, "network_id": None}
    admin_headers = {}

    try:
        # --- network namespaces + bridge ---
        run(["ip", "link", "add", BRIDGE, "type", "bridge"])
        run(["ip", "addr", "add", f"{HOST_IP}/24", "dev", BRIDGE])
        run(["ip", "link", "set", BRIDGE, "up"])
        for name, ns in NAMESPACES.items():
            run(["ip", "netns", "add", ns])
            veth = f"v-{name}"
            run(["ip", "link", "add", veth, "type", "veth", "peer", "name", "eth0"])
            run(["ip", "link", "set", "eth0", "netns", ns])
            run(["ip", "link", "set", veth, "master", BRIDGE])
            run(["ip", "link", "set", veth, "up"])
            ns_exec(name, ["ip", "link", "set", "lo", "up"])
            ns_exec(name, ["ip", "link", "set", "eth0", "up"])
            ns_exec(name, ["ip", "addr", "add", f"{UNDERLAY[name]}/24", "dev", "eth0"])
            ns_exec(name, ["ip", "route", "add", "default", "via", HOST_IP])
        Path("/proc/sys/net/ipv4/ip_forward").write_text("1\n")

        # --- control plane ---
        uvicorn_log = open(workdir / "uvicorn.log", "w")
        logs.append(uvicorn_log)
        uvicorn_proc = subprocess.Popen(
            [str(UVICORN), "app.main:app", "--host", "0.0.0.0", "--port", str(API_PORT)],
            cwd=BACKEND_ROOT,
            stdout=uvicorn_log,
            stderr=subprocess.STDOUT,
        )
        api_url = f"http://{HOST_IP}:{API_PORT}"
        wait_for(
            lambda: httpx.get(api_url + "/docs", timeout=1).status_code == 200,
            timeout=30,
            description="control plane HTTP",
        )

        with SessionLocal() as session:
            user = models.User(
                username=f"e2e-admin-{RUN_ID}", password_hash="x", is_admin=True
            )
            session.add(user)
            session.commit()
            cleanup_state["user_id"] = user.id
        admin_headers["Authorization"] = (
            "Bearer " + create_access_token({"sub": str(cleanup_state["user_id"])})
        )

        with httpx.Client(base_url=api_url, headers=admin_headers, timeout=30) as api:
            ca = api.post(
                "/api/v1/cas",
                json={"name": f"e2e-ca-{RUN_ID}", "valid_days": 3650},
            )
            ca.raise_for_status()
            cleanup_state["ca_id"] = ca.json()["id"]

            network = api.post(
                "/api/v1/networks",
                json={
                    "name": f"e2e-net-{RUN_ID}",
                    "cidr": "10.94.0.0/24",
                    "ca_id": cleanup_state["ca_id"],
                    "dns_domain": "e2e.nebula",
                },
            )
            network.raise_for_status()
            network_id = network.json()["id"]
            cleanup_state["network_id"] = network_id

            groups = {}
            for group_name in ("web", "db"):
                resp = api.post(
                    f"/api/v1/networks/{network_id}/groups",
                    json={"name": group_name},
                )
                resp.raise_for_status()
                groups[group_name] = resp.json()["id"]

            def setup_key(name):
                resp = api.post(
                    f"/api/v1/networks/{network_id}/setup-keys",
                    json={"name": f"{name}-{RUN_ID}"},
                )
                resp.raise_for_status()
                return resp.json()["key"]

            peer_dirs = {}
            for name in ("lh", "web", "db"):
                data_dir = workdir / name / "data"
                config_dir = workdir / name / "nebula"
                os_root = workdir / name / "osroot"
                peer_dirs[name] = (data_dir, config_dir, os_root)
                run(
                    [
                        str(AGENT),
                        "enroll",
                        "--management", api_url,
                        "--setup-key", setup_key(name),
                        "--name", name,
                        "--hostname", name,
                        "--data-dir", str(data_dir),
                        "--config-dir", str(config_dir),
                        "--nebula-bin", str(NEBULA),
                        "--nebula-cert-bin", str(NEBULA_CERT),
                        "--service-mode", "direct",
                        "--os-root", str(os_root),
                    ]
                )

            peers = api.get(f"/api/v1/networks/{network_id}/peers").json()["items"]
            peer_by_name = {peer["name"]: peer for peer in peers}
            lh_id = peer_by_name["lh"]["id"]
            web_id = peer_by_name["web"]["id"]
            db_id = peer_by_name["db"]["id"]
            lh_ip = peer_by_name["lh"]["ip"]
            web_ip = peer_by_name["web"]["ip"]
            db_ip = peer_by_name["db"]["ip"]

            def patch_peer(peer_id, payload):
                resp = api.patch(
                    f"/api/v1/networks/{network_id}/peers/{peer_id}",
                    json=payload,
                )
                resp.raise_for_status()

            patch_peer(
                lh_id,
                {
                    "is_lighthouse": True,
                    "lighthouse_endpoint": f"{UNDERLAY['lh']}:4242",
                },
            )
            patch_peer(web_id, {"group_ids": [groups["web"]]})
            patch_peer(db_id, {"group_ids": [groups["db"]]})

            # --- start agents inside namespaces ---
            for name, (data_dir, _, _) in peer_dirs.items():
                log = open(workdir / name / "agent.log", "w")
                logs.append(log)
                proc = subprocess.Popen(
                    [
                        "ip", "netns", "exec", NAMESPACES[name],
                        str(AGENT), "run", "--data-dir", str(data_dir),
                    ],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
                agent_procs.append(proc)

            def peers_online():
                status = api.get(
                    f"/api/v1/networks/{network_id}/status"
                ).json()
                return status["peers"]["online"] == 3

            wait_for(peers_online, timeout=45, description="all peers online")

            def overlay_ip(name, expected_ip):
                result = ns_exec(
                    name, ["ip", "-4", "addr", "show", "nebula0"], check=False
                )
                return result.returncode == 0 and expected_ip in result.stdout

            for name, expected_ip in (
                ("lh", lh_ip),
                ("web", web_ip),
                ("db", db_ip),
            ):
                wait_for(
                    lambda n=name, ip=expected_ip: overlay_ip(n, ip),
                    timeout=30,
                    description=f"nebula0 {name} {expected_ip}",
                )

            # --- TCP policy allow/deny ---
            listener_code = (
                "import socket,sys\n"
                "s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)\n"
                "s.bind((sys.argv[1],int(sys.argv[2]))); s.listen(10); s.settimeout(60)\n"
                "while True:\n"
                "  try:\n"
                "    c,_=s.accept(); c.sendall(b'ok'); c.close()\n"
                "  except socket.timeout:\n"
                "    break\n"
            )
            connect_code = (
                "import socket,sys\n"
                "s=socket.create_connection((sys.argv[1],int(sys.argv[2])),timeout=float(sys.argv[3]))\n"
                "print('ok')\n"
            )
            listener = subprocess.Popen(
                [
                    "ip", "netns", "exec", NAMESPACES["db"],
                    sys.executable, "-c", listener_code, db_ip, "8080",
                ]
            )
            agent_procs.append(listener)
            time.sleep(0.5)

            def can_connect():
                result = ns_exec(
                    "web",
                    [sys.executable, "-c", connect_code, db_ip, "8080", "2"],
                    check=False,
                )
                return result.returncode == 0

            if can_connect():
                raise RuntimeError("policy check: connection unexpectedly allowed before policy")

            policy = api.post(
                f"/api/v1/networks/{network_id}/policies",
                json={
                    "name": "web-to-db",
                    "source_group_id": groups["web"],
                    "dest_group_id": groups["db"],
                    "proto": "tcp",
                    "ports": ["8080"],
                },
            )
            policy.raise_for_status()
            wait_for(can_connect, timeout=30, description="policy applied")

            # --- lighthouse DNS ---
            def dns_resolves():
                result = ns_exec(
                    "web", ["dig", "+short", f"@{lh_ip}", "web.e2e.nebula"],
                    check=False,
                )
                return result.returncode == 0 and web_ip in result.stdout

            wait_for(dns_resolves, timeout=30, description="lighthouse DNS")

            # --- subnet route through web gateway ---
            route = api.post(
                f"/api/v1/networks/{network_id}/routes",
                json={
                    "name": "lan-192-168-77",
                    "kind": "subnet",
                    "cidr": "192.168.77.0/24",
                    "via_peer_id": web_id,
                    "group_ids": [groups["db"]],
                },
            )
            route.raise_for_status()
            reissue = api.post(
                f"/api/v1/networks/{network_id}/peers/{web_id}/reissue-cert"
            )
            reissue.raise_for_status()

            ns_exec("web", ["ip", "addr", "add", "192.168.77.1/32", "dev", "lo"])
            route_listener = subprocess.Popen(
                [
                    "ip", "netns", "exec", NAMESPACES["web"],
                    sys.executable, "-c", listener_code, "192.168.77.1", "8081",
                ]
            )
            agent_procs.append(route_listener)
            time.sleep(0.5)

            def route_works():
                result = ns_exec(
                    "db",
                    [sys.executable, "-c", connect_code, "192.168.77.1", "8081", "2"],
                    check=False,
                )
                return result.returncode == 0

            wait_for(route_works, timeout=30, description="subnet route")

            print("E2E_OK: peers online, policy deny/allow, DNS, subnet route")
    except Exception:
        for path in sorted(workdir.glob("*/agent.log")):
            print(f"--- {path.name} ---", file=sys.stderr)
            print(path.read_text(errors="replace")[-2000:], file=sys.stderr)
        log = workdir / "uvicorn.log"
        if log.exists():
            print("--- uvicorn.log ---", file=sys.stderr)
            print(log.read_text(errors="replace")[-2000:], file=sys.stderr)
        raise
    finally:
        for proc in agent_procs:
            if proc.poll() is None:
                proc.terminate()
        time.sleep(0.5)
        for proc in agent_procs:
            if proc.poll() is None:
                proc.kill()
        if uvicorn_proc is not None:
            uvicorn_proc.terminate()
            try:
                uvicorn_proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                uvicorn_proc.kill()
        for ns in NAMESPACES.values():
            subprocess.run(["ip", "netns", "del", ns], check=False, capture_output=True)
        subprocess.run(["ip", "link", "del", BRIDGE], check=False, capture_output=True)
        Path("/proc/sys/net/ipv4/ip_forward").write_text(old_forward + "\n")

        with SessionLocal() as session:
            network_id = cleanup_state["network_id"]
            if network_id:
                session.execute(
                    delete(models.DnsRecord).where(
                        models.DnsRecord.network_id == network_id
                    )
                )
                session.execute(
                    delete(models.RouteGroup).where(
                        models.RouteGroup.route_id.in_(
                            session.query(models.Route.id).filter(
                                models.Route.network_id == network_id
                            )
                        )
                    )
                )
                session.execute(
                    delete(models.Route).where(models.Route.network_id == network_id)
                )
                session.execute(
                    delete(models.Policy).where(models.Policy.network_id == network_id)
                )
                session.execute(
                    delete(models.SetupKey).where(
                        models.SetupKey.network_id == network_id
                    )
                )
                session.execute(
                    delete(models.NodeGroup).where(
                        models.NodeGroup.node_id.in_(
                            session.query(models.Node.id).filter(
                                models.Node.network_id == network_id
                            )
                        )
                    )
                )
                session.execute(
                    delete(models.Node).where(models.Node.network_id == network_id)
                )
                session.execute(
                    delete(models.Group).where(models.Group.network_id == network_id)
                )
                session.execute(
                    delete(models.Network).where(models.Network.id == network_id)
                )
            if cleanup_state["ca_id"]:
                session.execute(
                    delete(models.CA).where(models.CA.id == cleanup_state["ca_id"])
                )
            if cleanup_state["user_id"]:
                session.execute(
                    delete(models.User).where(models.User.id == cleanup_state["user_id"])
                )
            session.commit()

        for log in logs:
            try:
                log.close()
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
