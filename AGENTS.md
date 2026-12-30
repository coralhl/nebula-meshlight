# AGENTS.md

## Project Overview

`nebula-meshlight` (Nebula Meshlight, short name NML) is a self-hosted NetBird-like control plane for Nebula overlay networks.

Components:

- `backend/app/` — FastAPI control plane, SQLAlchemy models, Alembic migrations, desired-state compiler, admin API `/api/v1`, agent API `/api/agent/v1`, setup wizard API.
- `frontend/` — React + TypeScript + Vite web UI. Built into `frontend/dist` and served by FastAPI.
- `mcp-server/` — Python MCP server (`nebula-meshlight-mcp`) using NML API tokens.
- `agent/` — Go peer agent (`nebula-agent`): enroll, state polling, config apply/reload, DNS server on lighthouse, systemd-resolved / gateway / exit routing, self-update.
- `bin/` — local Linux amd64 binaries `nebula`, `nebula-cert`, `nebula-agent` (ignored by git; needed by tests, install routes and Docker build).
- `backend/alembic/` — database migrations. Baseline schema is `0001_initial_schema`; current head is `0009_api_tokens`.
- `deploy/` — `nebula-meshlight.service` (user systemd unit), Docker entrypoint и пример стека `deploy/stack/compose.yaml`.
- `docs/` — deployment, user guides and `docs/MCP.md`.
- `backend/tests/` — pytest API/model/security tests and `backend/tests/e2e/agent_e2e.py` (requires root and `/dev/net/tun`).

## Environment Setup

```bash
cd nebula-meshlight
python -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
```

`.env` in project root is loaded automatically by the app and Alembic. Required variables:

- `DATABASE_URL` — PostgreSQL URL, e.g. `postgresql+psycopg2://nebula:password@127.0.0.1:5432/nebula_meshlight`.
- `SECRET_KEY` — at least 32 bytes.
- `NEBULA_MASTER_KEY` — valid Fernet key; encrypts CA private keys and DB-stored secrets. Losing it makes stored secrets unrecoverable.

Optional variables: `ACCESS_TOKEN_EXPIRE_MINUTES`, `SQL_ECHO`, `NEBULA_BIN`, `NEBULA_CERT_BIN`, `POSTGRES_*`, `APP_PORT`, `APP_DATABASE_URL`.

Local PostgreSQL:

```bash
docker compose up -d postgres
.venv/bin/alembic -c backend/alembic.ini upgrade head
```

## Commands

### Control plane (host)

```bash
systemctl --user enable --now nebula-meshlight.service
# or manually:
.venv/bin/uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8300
```

Admin bootstrap:

```bash
.venv/bin/python backend/scripts/create_admin.py --username admin
```

Swagger: `http://127.0.0.1:8300/docs`; UI: `http://127.0.0.1:8300/`; first-run wizard: `/setup`.

### Docker

```bash
docker compose up -d --build
```

`app` service applies migrations on start. Its `DATABASE_URL` is resolved as `APP_DATABASE_URL` (explicit override) → `DATABASE_URL` → local `postgres` compose service. Docker build expects binaries in `bin/`.

### Tests and checks

```bash
.venv/bin/python -m pytest -q backend/tests
.venv/bin/alembic -c backend/alembic.ini check
find backend/app backend/alembic backend/tests -name '*.py' -print0 | xargs -0 .venv/bin/python -m py_compile
```

`backend/tests/test_nebula_binaries.py` uses real `bin/nebula-cert` and is skipped if missing.

### Frontend

```bash
cd frontend
npm install
npm run build          # tsc --noEmit && vite build -> frontend/dist
npm run dev            # dev server on 5173, proxies /api to 127.0.0.1:8300
```

### Go agent

```bash
cd agent
gofmt -w .
go test ./...
go vet ./...
go build -o ../bin/nebula-agent ./cmd/nebula-agent
```

### Nebula binaries

```bash
mkdir -p bin
curl -fsSL -o /tmp/nebula.tar.gz \
  https://github.com/slackhq/nebula/releases/download/v1.12.0/nebula-linux-amd64.tar.gz
tar -xzf /tmp/nebula.tar.gz -C bin nebula nebula-cert
chmod +x bin/nebula bin/nebula-cert
```

### E2E

`backend/tests/e2e/agent_e2e.py` requires root, `/dev/net/tun`, `ip`, `nft`, `dig`, `sysctl` and a configured DB:

```bash
sudo .venv/bin/python backend/tests/e2e/agent_e2e.py
```

## Code Conventions

### Python

- Imports: stdlib → third-party → local; absolute imports (`from app import models, schemas`).
- 4 spaces; line length ~120; f-strings.
- Type hints on functions.
- Pydantic v2 schemas live in `backend/app/schemas/` (package). Requests reject unknown fields; PATCH models use `PatchModel`.
- Error envelope: raise `ApiError(status, code, detail, fields=...)`; handlers are in `backend/app/errors.py`.
- Business logic lives in `backend/app/crud/`; routers are thin and add audit events via `crud.audit.record_event`.
- SQLAlchemy models in `backend/app/models.py`; relationships and serialization properties live there.
- Migrations: `0001_initial_schema` is the baseline created from ORM metadata. After changing models, add a new revision under `backend/alembic/versions/`; never edit applied migrations or the baseline once deployed.
- New admin endpoints: nested under `/api/v1/networks/{network_id}/...`, admin dependency `get_current_admin`; agent endpoints use `get_current_agent`.
- Desired state compiler: `backend/app/crud/state.py`; certificate issuance: `backend/app/crud/certs.py`.
- System settings runtime overrides: `backend/app/crud/settings.py` (DB overrides `.env`; bootstrap values `DATABASE_URL`, `NEBULA_MASTER_KEY` stay in `.env`).
- Never return or log secrets (private keys, setup key plaintext, agent tokens, passwords, `SECRET_KEY`).

### Go agent

- Structured packages under `agent/internal/` (`api`, `agent`, `state`, `dns`, `osconfig`, `nebulactl`, `enroll`, `logging`, `selfupdate`).
- `systemd` is the default service mode; `direct` runs nebula as a child process for containers/tests.
- Structured logfmt agent logging (enroll, state apply/reload/restart, DNS/OS changes, errors). Default target is journald via stderr (`journalctl -u nebula-agent`); optional file target with rotation (`--log-target file --log-file ... --log-max-size-mb 10 --log-max-files 5`). Last 80 lines are sent in heartbeat and available to admins via `GET /api/v1/networks/{network_id}/peers/{peer_id}/logs` and the Peers UI. `direct` nebula output goes to `<data-dir>/nebula.log`.
- Tests must not require real TUN; use temp dirs and injected/fake runners.

### TypeScript/React

- React 19 + Vite + TypeScript strict; router in `frontend/src/App.tsx`, API client in `frontend/src/api.ts`, types in `frontend/src/types.ts`.
- Pages in `frontend/src/pages/`; shared components in `frontend/src/components/`.
- All UI strings are localized through `frontend/src/i18n` (Russian and English, `t('исходная строка')` + dictionaries in `i18n/dicts/`); switch language from the sidebar/login/wizard. API paths go through `api.ts`.
- After changes run `npm run build`; FastAPI serves `frontend/dist`.

## Common Runtime Paths

- Peer config: `/etc/nebula/{ca.crt,node.crt,node.key,config.yml}`.
- Agent config/state: `/var/lib/nebula-agent/{agent.json,applied.json,nebula.log}`.
- Systemd units: `nebula.service`, `nebula-agent.service`.
- Active control plane stack: `10.11.12.14:8300` (Docker Compose stack managed by Dockhand, `/mnt/nvme/appdata/dockhand/stacks/home-docker/nebula-meshlight`); PostgreSQL `10.11.12.14:5433`, database `nebula_meshlight`. The old user unit on 10.11.12.16 was removed.
- Stack persistent data uses bind mounts: `/mnt/nvme/databases/nebula-meshlight` for PostgreSQL and `/mnt/nvme/appdata/nebula-meshlight/lighthouse/{data,config}` for the lighthouse agent/Nebula config.
- Stack includes `lighthouse` service (`lh2`, overlay `10.100.0.3`, endpoint `10.11.12.14:4243` UDP → container `4242`). The old lighthouse on `10.11.12.16` (`peer-dev`, `10.100.0.1`) is now an ordinary peer; the old `nebula-db-dev` database on `10.11.12.14` was removed.
- All agents connect directly to `http://10.11.12.14:8300`; the transitional proxy on 10.11.12.16 was removed.
- Download artifacts: `/downloads/{nebula,nebula-cert,nebula-agent,nebula.service,nebula-agent.service}`.
- Installer/update scripts: `/install.sh`, `/update-agent.sh`.

## Security Rules

- Required env secrets; never commit `.env`.
- CA private keys and DB-stored `SECRET_KEY` are encrypted with `NEBULA_MASTER_KEY`.
- Setup keys and agent tokens are stored hashed; plaintext setup key is shown once.
- Desired config and certs are delivered only over HTTPS in production.
- Policies are directional and default-deny in Nebula.
- `bin/`, `.venv/`, `.env`, `frontend/node_modules/` are gitignored.

## Documentation

- `docs/DEPLOYMENT.md` — deployment, Docker, reverse proxy, LXC/TUN, updates, backup, troubleshooting.
- `docs/ROADMAP.md` — план развития (самовосстановление агента, доступы, бэкапы, обновления).
- `docs/USER_GUIDE.md` — UI workflow and feature guide.
- `README.md` — quick start and project overview.
- `agent/README.md`, `frontend/README.md`, `backend/tests/e2e/README.md` — component notes.
