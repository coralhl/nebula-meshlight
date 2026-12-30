# Nebula Meshlight

**Nebula Meshlight** (сокращённо **NML**, репозиторий `nebula-meshlight`) — self-hosted control plane для [Nebula](https://github.com/slackhq/nebula) overlay-сетей: CA, peers, группы, направленные политики, ресурсы, exit nodes, DNS, сертификаты, обновления, интерактивная карта сети и журнал операций.

## Возможности

- **CA и сертификаты**: создание CA, выпуск и перевыпуск сертификатов peer'ов через `nebula-cert`, шифрование приватных ключей CA в БД (`NEBULA_MASTER_KEY`).
- **Сети и peer'ы**: оверлейные сети с CIDR и DNS-доменом, setup keys, lighthouse/relay, включение/отключение и отзыв peer'ов.
- **Доступ**: группы peer'ов, направленные политики (peer-группа / ресурс / группа ресурсов, `tcp`/`udp`/`icmp`/`any` и порты), ресурсы за routing peer'ами и exit nodes.
- **DNS**: записи и алиасы в домене сети, DNS-сервер на lighthouse, split DNS через systemd-resolved на клиентах.
- **Go-агент** (`nebula-agent`): enroll, получение desired state, применение конфигурации, reload/restart Nebula, DNS/маршрутизация/NAT, логирование в journald (или файл с ротацией), самообновление.
- **Обновления**: проверка версий `nebula`/`nebula-cert` по GitHub Releases, версия и SHA-256 пакета `nebula-agent`, статус агентов, скрипт обновления одной командой.
- **Web UI**: React + TypeScript + Vite, RU/EN локализация, светлая/тёмная тема, интерактивная карта сети, мастер первичной настройки.
- **Эксплуатация**: журнал операций, просмотр логов peer'ов, системные настройки, Docker Compose и systemd-юнит.

## Архитектура

- `app/` — FastAPI control plane, SQLAlchemy, Alembic, желаемое состояние агента, админский API `/api/v1` и API агента `/api/agent/v1`.
- `web/` — интерфейс React + TypeScript + Vite; собирается в `web/dist` и раздаётся FastAPI.
- `agent/` — Go-агент `nebula-agent` для Linux.
- `bin/` — локальные бинарники `nebula`, `nebula-cert`, `nebula-agent` (не хранятся в git; нужны для тестов, установки peer'ов и Docker-сборки).
- `alembic/` — миграции БД; базовая схема — `0001_initial_schema`.
- `docs/` — [развёртывание](docs/DEPLOYMENT.md) и [руководство пользователя](docs/USER_GUIDE.md).

## Быстрый старт (Docker Compose)

1. Скопируйте `.env.example` в `.env` и задайте значения:

```sh
cp .env.example .env
# DATABASE_URL — PostgreSQL для приложения (или оставьте для локального postgres из compose)
# SECRET_KEY — не короче 32 байт: openssl rand -hex 32
# NEBULA_MASTER_KEY — Fernet-ключ:
# python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

2. Подготовьте бинарники в `bin/` (если их ещё нет) — см. раздел ниже.

3. Запустите:

```sh
docker compose up -d --build
```

Сервис `app` выполнит `alembic upgrade head` и запустит API/UI на `APP_PORT` (по умолчанию `8300`). Внешний PostgreSQL задаётся через `DATABASE_URL`; `APP_DATABASE_URL` нужен только если контейнер должен подключаться к другой БД, чем приложение на хосте.

## Docker-образ

CI (`.github/workflows/build-n-publish.yml`) собирает multiarch-образ (`linux/amd64,linux/arm64`) и публикует его:

- Docker Hub: `coralhl/nebula-meshlight:latest`
- приватный registry: `reg.xciii.ru/coral/nebula-meshlight:latest`

`Dockerfile` самодостаточный: собирает web-UI, Go-агент и скачивает `nebula`/`nebula-cert` нужной архитектуры. Для запуска готового образа вместе с PostgreSQL используйте пример стека в [deploy/stack/compose.yaml](deploy/stack/compose.yaml).

## Локальный запуск

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/alembic upgrade head
.venv/bin/python scripts/create_admin.py --username admin
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8300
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

## Веб-интерфейс

```sh
cd web
npm install
npm run dev      # http://127.0.0.1:5173, /api проксируется на 127.0.0.1:8300
npm run build    # tsc --noEmit && vite build -> web/dist
```

## Миграции БД

Базовая схема создаётся одной миграцией `0001_initial_schema` из текущих ORM-моделей (`app/models.py`). После изменения моделей создавайте новую миграцию:

```sh
.venv/bin/alembic revision --autogenerate -m "describe change"
.venv/bin/alembic upgrade head
.venv/bin/alembic check
```

## Тесты

```sh
.venv/bin/python -m pytest -q
.venv/bin/alembic check

cd agent && go test ./... && go vet ./...
cd web && npm run build
```

E2E с реальными бинарниками требует root и `/dev/net/tun`:

```sh
sudo .venv/bin/python tests/e2e/agent_e2e.py
```

## Безопасность

- Никогда не коммитьте `.env`, приватные ключи и дампы БД — они добавлены в `.gitignore`.
- Приватные ключи CA и секреты в БД шифруются `NEBULA_MASTER_KEY`; при его потере восстановить CA нельзя.
- Setup keys и токены агентов хранятся в виде хешей; plaintext показывается один раз.
- В production передавайте конфигурацию и сертификаты агентам только по HTTPS.

Подробности — в [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) и [docs/USER_GUIDE.md](docs/USER_GUIDE.md).
