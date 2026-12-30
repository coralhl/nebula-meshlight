"""FastAPI main application for Nebula Meshlight.

Provides REST API endpoints for managing Nebula VPN network configuration.
Uses PostgreSQL, SQLAlchemy ORM, Alembic migrations, JWT authentication.

Routes:
- /api/auth - Login and JWT issuing
- /api/v1/auth - Current user
- /api/v1/cas - Certificate Authorities
- /api/v1/networks - Networks and network status
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .errors import install_error_handlers
from .utils.request_context import reset_request_source, set_request_source
from .routers import agent, auth, install, invitations, setup
from .routers.v1 import auth as auth_v1
from .routers.v1 import (
    api_tokens,
    audit,
    backup,
    cas,
    dns_records,
    groups,
    invitations as invitations_v1,
    networks,
    peers,
    policies,
    resources,
    routes,
    settings,
    setup_keys,
    updates,
    users,
)

app = FastAPI(title="Nebula Meshlight API")
install_error_handlers(app)


@app.middleware("http")
async def request_source_middleware(request: Request, call_next):
    raw_source = request.headers.get("X-NML-Source", "").strip().lower()
    source = raw_source[:32] if raw_source in {"mcp"} else None
    token = set_request_source(source)
    try:
        return await call_next(request)
    finally:
        reset_request_source(token)

# Роутеры
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(setup.router, prefix="/api/setup", tags=["setup"])
app.include_router(install.router, tags=["install"])
app.include_router(
    invitations.router, prefix="/api/invitations", tags=["invitations"]
)
app.include_router(auth_v1.router, prefix="/api/v1/auth", tags=["v1-auth"])
app.include_router(cas.router, prefix="/api/v1/cas", tags=["v1-cas"])
app.include_router(backup.router, prefix="/api/v1/backup", tags=["v1-backup"])
app.include_router(
    api_tokens.router, prefix="/api/v1/api-tokens", tags=["v1-api-tokens"]
)
app.include_router(users.router, prefix="/api/v1/users", tags=["v1-users"])
app.include_router(
    invitations_v1.router,
    prefix="/api/v1/invitations",
    tags=["v1-invitations"],
)
app.include_router(networks.router, prefix="/api/v1/networks", tags=["v1-networks"])
app.include_router(
    groups.router,
    prefix="/api/v1/networks/{network_id}/groups",
    tags=["v1-groups"],
)
app.include_router(
    setup_keys.router,
    prefix="/api/v1/networks/{network_id}/setup-keys",
    tags=["v1-setup-keys"],
)
app.include_router(
    policies.router,
    prefix="/api/v1/networks/{network_id}/policies",
    tags=["v1-policies"],
)
app.include_router(
    routes.router,
    prefix="/api/v1/networks/{network_id}/routes",
    tags=["v1-routes"],
)
app.include_router(
    dns_records.router,
    prefix="/api/v1/networks/{network_id}/dns-records",
    tags=["v1-dns-records"],
)
app.include_router(
    peers.router,
    prefix="/api/v1/networks/{network_id}/peers",
    tags=["v1-peers"],
)
app.include_router(
    resources.router,
    prefix="/api/v1/networks/{network_id}/resources",
    tags=["v1-resources"],
)
app.include_router(
    resources.groups_router,
    prefix="/api/v1/networks/{network_id}/resource-groups",
    tags=["v1-resource-groups"],
)
app.include_router(settings.router, prefix="/api/v1/settings", tags=["v1-settings"])
app.include_router(updates.router, prefix="/api/v1/updates", tags=["v1-updates"])
app.include_router(audit.router, prefix="/api/v1/audit-events", tags=["v1-audit"])
app.include_router(agent.router, prefix="/api/agent/v1", tags=["agent"])

WEB_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if (WEB_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

if WEB_DIST.is_dir():

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        """Serve the built SPA and keep unknown /api paths as 404."""
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (WEB_DIST / full_path).resolve()
        try:
            candidate.relative_to(WEB_DIST.resolve())
        except ValueError:
            raise HTTPException(status_code=404, detail="Not Found")
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(WEB_DIST / "index.html")
