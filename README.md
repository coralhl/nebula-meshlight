# Nebula Meshlight

**Nebula Meshlight** (сокращённо **NML**, репозиторий `nebula-meshlight`) — self-hosted control plane для [Nebula](https://github.com/slackhq/nebula) overlay-сетей: CA, peers, группы, направленные политики, ресурсы, exit nodes, DNS, сертификаты, обновления, интерактивная карта сети и журнал операций.

## Возможности

- **CA и сертификаты**: создание CA, выпуск и автопродление сертификатов peer'ов через `nebula-cert`, шифрование приватных ключей CA в БД (`NEBULA_MASTER_KEY`).
- **Сети и peer'ы**: оверлейные сети с CIDR и DNS-доменом, setup keys, lighthouse/relay, включение/отключение и отзыв peer'ов.
- **Доступ**: группы peer'ов, направленные политики (peer-группа / ресурс / группа ресурсов, `tcp`/`udp`/`icmp`/`any` и порты), ресурсы за routing peer'ами и exit nodes.
- **DNS**: записи и алиасы в домене сети, DNS-сервер на lighthouse, split DNS через systemd-resolved на клиентах.
- **Go-агент** (`nebula-agent`): enroll, получение desired state, применение конфигурации, reload/restart Nebula, DNS/маршрутизация/NAT, логирование в journald (или файл с ротацией), самообновление. Бинарники публикуются в GitHub Releases.
- **MCP-сервер**: `coralhl/nebula-meshlight-mcp` с read-only и write-tools (dry-run + confirm), API-токены с RBAC и audit-меткой `source=mcp`; см. [docs/MCP.md](docs/MCP.md).
- **Обновления**: проверка версий `nebula`/`nebula-cert` по GitHub Releases, версия и SHA-256 пакета `nebula-agent`, статус агентов, скрипт обновления одной командой.
- **Web UI**: React + TypeScript + Vite, RU/EN локализация, светлая/тёмная тема, интерактивная карта сети, мастер первичной настройки.
- **Эксплуатация**: журнал операций, просмотр логов peer'ов, системные настройки, Docker Compose и systemd-юнит.

## Структура репозитория

- `backend/` — FastAPI control plane, SQLAlchemy, Alembic, желаемое состояние агента, API `/api/v1` и `/api/agent/v1`, тесты и скрипты:
  - `backend/app/` — код приложения;
  - `backend/alembic/` — миграции БД (базовая схема `0001_initial_schema`);
  - `backend/scripts/` — `create_admin.py` и вспомогательные скрипты;
  - `backend/tests/` — pytest и e2e.
- `frontend/` — React + TypeScript + Vite; собирается в `frontend/dist` и раздаётся FastAPI.
- `agent/` — Go-агент `nebula-agent` для Linux/Windows и GUI-компаньон на Fyne.
- `mcp-server/` — MCP-сервер для управления NML через AI-клиенты.
- `deploy/` — Docker entrypoint, systemd-юнит и пример стека `deploy/stack/compose.yaml`.
- `docs/` — [развёртывание](docs/DEPLOYMENT.md) и [руководство пользователя](docs/USER_GUIDE.md).
- `bin/` — локальные бинарники `nebula`, `nebula-cert`, `nebula-agent` (не хранятся в git; нужны для локальных тестов, установки peer'ов и systemd-развёртывания).

## Быстрый старт (Docker Compose)

1. Скопируйте `.env.example` в `.env` и задайте значения:

```sh
cp .env.example .env
# DATABASE_URL — PostgreSQL для приложения (или оставьте для локального postgres из compose)
# SECRET_KEY — не короче 32 байт: openssl rand -hex 32
# NEBULA_MASTER_KEY — Fernet-ключ:
# python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

2. Запустите:

```sh
docker compose up -d --build
```

Dockerfile самодостаточный: собирает frontend, Go-агент и скачивает `nebula`/`nebula-cert` нужной архитектуры. Сервис `app` выполнит `alembic upgrade head` и запустит API/UI на `APP_PORT` (по умолчанию `8300`). Внешний PostgreSQL задаётся через `DATABASE_URL`; `APP_DATABASE_URL` нужен только если контейнер должен подключаться к другой БД, чем приложение на хосте.

## Docker-образ

CI (`.github/workflows/build-n-publish.yml`) собирает multiarch-образ (`linux/amd64,linux/arm64`) и публикует его в Docker Hub: `coralhl/nebula-meshlight:latest` и тег с SHA коммита.

Для запуска готового образа вместе с PostgreSQL и lighthouse используйте пример стека в [deploy/stack/compose.yaml](deploy/stack/compose.yaml). Постоянные данные в примере вынесены в bind-монтирования.

## Локальный запуск

```sh
python -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

.venv/bin/alembic -c backend/alembic.ini upgrade head
.venv/bin/python backend/scripts/create_admin.py --username admin
.venv/bin/uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8300
```

Swagger UI: `http://127.0.0.1:8300/docs`, ReDoc: `http://127.0.0.1:8300/redoc`, UI: `http://127.0.0.1:8300/`.

Первый запуск без администратора открывает мастер настройки (`/setup`): создание администратора, CA, сети, lighthouse и базовых параметров.

## Бинарники Nebula и агента

```sh
mkdir -p bin
curl -fsSL -o /tmp/nebula.tar.gz \
  https://github.com/slackhq/nebula/releases/download/v1.12.0/nebula-linux-amd64.tar.gz
tar -xzf /tmp/nebula.tar.gz -C bin nebula nebula-cert
chmod +x bin/nebula bin/nebula-cert

cd agent
go build -o ../bin/nebula-agent ./cmd/nebula-agent
cd ..
```

Готовые бинарники `nebula-agent` также публикуются в GitHub Releases (Linux amd64/arm64 + `sha256sums.txt`).

## Веб-интерфейс

```sh
cd frontend
npm install
npm run dev      # http://127.0.0.1:5173, /api проксируется на 127.0.0.1:8300
npm run build    # tsc --noEmit && vite build -> frontend/dist
```

## Миграции БД

Базовая схема создаётся одной миграцией `0001_initial_schema` из текущих ORM-моделей (`backend/app/models.py`). После изменения моделей создавайте новую миграцию:

```sh
.venv/bin/alembic -c backend/alembic.ini revision --autogenerate -m "describe change"
.venv/bin/alembic -c backend/alembic.ini upgrade head
.venv/bin/alembic -c backend/alembic.ini check
```

## Тесты

```sh
.venv/bin/python -m pytest -q backend/tests
.venv/bin/alembic -c backend/alembic.ini check

cd agent && go test ./... && go vet ./...
cd frontend && npm run build
```

E2E с реальными бинарниками требует root и `/dev/net/tun`:

```sh
sudo .venv/bin/python backend/tests/e2e/agent_e2e.py
```

## Безопасность

- Никогда не коммитьте `.env`, приватные ключи и дампы БД — они добавлены в `.gitignore`.
- Приватные ключи CA и секреты в БД шифруются `NEBULA_MASTER_KEY`; при его потере восстановить CA нельзя.
- Setup keys и токены агентов хранятся в виде хешей; plaintext показывается один раз.
- В production передавайте конфигурацию и сертификаты агентам только по HTTPS.

## Лицензия

[MIT](LICENSE)

Подробности — в [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) и [docs/USER_GUIDE.md](docs/USER_GUIDE.md).
