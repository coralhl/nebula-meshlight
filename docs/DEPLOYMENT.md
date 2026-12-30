# Развёртывание Nebula Meshlight (control plane)

Документ описывает установку control plane (Nebula Meshlight, сокращённо NML, репозиторий `nebula-meshlight`) в Docker и на хост с systemd, настройку HTTPS, первого запуска, подключение peer'ов и обновления.

## 1. Архитектура

- **control plane** (Nebula Meshlight): FastAPI + React UI + PostgreSQL. Хранит CA, сети, peer'ы, группы, политики, ресурсы, DNS, настройки, журнал операций. Выпускает сертификаты через `nebula-cert`.
- **web UI**: статика в `frontend/dist`, раздаётся FastAPI на `/`.
- **peer agent** (`nebula-agent`, Go): ставится на каждый Linux-хост, получает desired state, пишет конфиг Nebula, запускает/перезагружает `nebula`, управляет DNS/маршрутами/NAT.
- **данные**: сам `nebula` (P2P, lighthouse, relay, firewall). Lighthouses — всегда доступные peer'ы; один lighthouse обязателен для discovery.

## 2. Требования

- Linux x86_64 для control plane-контейнера (в образ копируются amd64-бинарники из `bin/`).
- Docker + Docker Compose (рекомендуемый вариант) или Python 3.14 / Node 22 / PostgreSQL 18 при ручной установке.
- Домен и reverse proxy с TLS для внешнего доступа (например, `https://neb.xciii.ru`).
- Peer-хосты: Linux, root, `/dev/net/tun`, доступ к control plane по HTTPS/HTTP и UDP 4242 для lighthouse.
- Для LXC peer'ов TUN нужно пробросить с хоста (см. раздел 6).

### 2.1. Агенты: Docker и Windows

**Linux-контейнер:**

```sh
cd deploy/agent
docker compose run --rm nebula-agent enroll \
  --management https://control.example.com:8300 \
  --setup-key nbsk_... --name peer-name --service-mode direct
docker compose up -d
```

Образ `coralhl/nebula-meshlight-agent` (linux/amd64, linux/arm64) содержит `nebula-agent`, `nebula` и `nebula-cert`. Используется `network_mode: host`, `/dev/net/tun`, `NET_ADMIN`, `NET_RAW`, bind-каталоги `data` и `config`. Для lighthouse пробросьте UDP 4242.

**Windows:**

Скачайте `nebula-meshlight-agent-windows-amd64.zip` из GitHub Release и распакуйте. В PowerShell от администратора:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 `
  -Management https://control.example.com:8300 `
  -SetupKey nbsk_... -Name laptop-1
```

Скрипт устанавливает бинарники и `wintun.dll`, выполняет enroll и создаёт службу `NebulaMeshlightAgent`. На Windows не применяются Linux-настройки ОС (DNS/resolver, NAT gateway/exit node, policy routing); `nebula-agent update` не поддерживается — обновляйте повторным запуском `install.ps1`. Подробнее: `agent/README.md`.

## 3. Переменные окружения

Файл `.env` в корне проекта (не коммитить, права `600`). Пример: `.env.example`.

Обязательные:

- `DATABASE_URL` — строка подключения приложения (для хоста или внешней БД).
- `SECRET_KEY` — минимум 32 байта (`openssl rand -hex 32`).
- `NEBULA_MASTER_KEY` — Fernet-ключ для шифрования CA-ключей и `SECRET_KEY` в БД. Сгенерировать:
  ```sh
  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  ```
  **Потеря `NEBULA_MASTER_KEY` делает сохранённые CA-ключи и секреты нерасшифровываемыми.**

Docker Compose:

- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_PORT` — локальный PostgreSQL (нужны только при использовании сервиса `postgres` из compose; `POSTGRES_DB`/`USER`/`PORT` имеют значения по умолчанию `nebula_meshlight`/`nebula`/`5432`, обязателен только `POSTGRES_PASSWORD`).
- `APP_PORT` — внешний порт API/UI (по умолчанию `8300`).
- `APP_DATABASE_URL` — необязательное переопределение URL БД только для контейнера `app`. Если не задан, используется `DATABASE_URL`, а при его отсутствии — локальный сервис `postgres` (`postgres:5432`). Задавайте, только если контейнер должен подключаться к другой БД, чем приложение на хосте.

Опциональные: `ACCESS_TOKEN_EXPIRE_MINUTES`, `SQL_ECHO`, `NEBULA_BIN`, `NEBULA_CERT_BIN`.

Часть настроек можно менять в UI: `/settings` (внешний URL, TTL setup key, интервал опроса, срок сертификата peer'а, `SECRET_KEY`, время жизни JWT, пути к `nebula`/`nebula-cert`). Значения из настроек перекрывают `.env`; кнопка «Вернуть значения из .env» сбрасывает переопределения.

Только `.env` (bootstrap): `DATABASE_URL`, `NEBULA_MASTER_KEY`, `SQL_ECHO`.

## 4. Подготовка бинарников

`bin/` не хранится в git. Нужны три файла:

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

Эти файлы нужны control plane (выпуск сертификатов, раздача `/downloads/*` и `install.sh`) и Docker-образу.

## 5. Запуск control plane

### 5.1. Docker Compose (рекомендуется)

```sh
docker compose up -d --build
```

Что происходит:

- собирается образ `app`: web UI (Node), Python-зависимости, копируются `backend/`, `agent/systemd/`, `bin/`, `frontend/dist`;
- `app` ждёт healthy `postgres`, выполняет `alembic upgrade head` и запускает uvicorn на `APP_PORT` (по умолчанию `8300`);
- контейнер работает от непривилегированного пользователя `nebula`;
- healthcheck: `/api/setup/status`.

Проверка:

```sh
docker compose ps
curl http://127.0.0.1:8300/api/setup/status
```

Остановить: `docker compose down` (том `pgdata` сохраняется). Обновить: заменить бинарники в `bin/`, затем `docker compose up -d --build`.

Если локальный том PostgreSQL был создан со старым паролем, а `POSTGRES_PASSWORD` в `.env` изменён, контейнер `app` получит ошибку аутентификации. Для существующей внешней БД задайте `DATABASE_URL` (или `APP_DATABASE_URL` для отдельной БД контейнера); для локальной — пересоздайте том или синхронизируйте пароль.

### 5.2. Хост с systemd (user service)

```sh
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/alembic -c backend/alembic.ini upgrade head
cp deploy/nebula-meshlight.service ~/.config/systemd/user/nebula-meshlight.service
systemctl --user daemon-reload
systemctl --user enable --now nebula-meshlight.service
```

Логи: `journalctl --user -u nebula-meshlight -f`. Порт задаётся в `ExecStart` юнита.

Запуск вручную для отладки:

```sh
.venv/bin/uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8300
```

## 6. HTTPS и внешний URL

Control plane сам слушает HTTP. Для внешнего адреса поставьте reverse proxy с TLS.

Пример Caddy (автоматический Let's Encrypt):

```caddyfile
neb.xciii.ru {
    reverse_proxy 127.0.0.1:8300
}
```

Пример nginx:

```nginx
server {
    listen 443 ssl;
    server_name neb.xciii.ru;

    ssl_certificate     /etc/letsencrypt/live/neb.xciii.ru/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/neb.xciii.ru/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8300;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

После настройки укажите в UI **Настройки → Внешний URL control plane** = `https://neb.xciii.ru`. Он подставляется в команды enroll/установки на странице Setup keys и Install. Уже enrolled агенты хранят свой `management_url` в `/var/lib/nebula-agent/agent.json`.

## 7. Первый запуск

1. Откройте `http://<control-plane>:8300/` (или внешний HTTPS URL).
2. Если пользователей ещё нет, откроется **Мастер первичных настроек** (`/setup`):
   - администратор;
   - CA;
   - сеть (CIDR и DNS-домен);
   - lighthouse: setup key, endpoint, проверка peer'а и назначение lighthouse;
   - настройки по умолчанию.
3. Либо создайте администратора вручную:
   ```sh
   .venv/bin/python backend/scripts/create_admin.py --username admin
   ```
   и войдите на `/login`.


## 8. Установка peer'ов

### 8.1. Подготовка хоста

- Linux x86_64, root, `curl`.
- `/dev/net/tun` должен существовать. На LXC-хосте пробросьте TUN с хоста LXC:

  ```conf
  # /etc/pve/lxc/<VMID>.conf (Proxmox) или аналог LXC
  lxc.cgroup2.devices.allow: c 10:200 rwm
  lxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file
  ```

  На хосте LXC: `sudo modprobe tun`, затем перезапуск контейнера. Проверка внутри: `ls -l /dev/net/tun`.

- Для lighthouse: публичный/доступный адрес и открытый UDP 4242 на хосте.

### 8.2. Установка одной командой

В UI: **Setup keys → Создать ключ** (заполните «Имя peer'а») → **Перейти к установке**. На странице `/install` подставятся setup key и имя, готовая команда:

```sh
curl -fsSL https://neb.xciii.ru/install.sh | sudo bash -s -- \
  --management https://neb.xciii.ru \
  --setup-key nbsk_... \
  --name laptop-1
```

Опции: `--hostname <host>`, `--service-mode systemd|direct`, `--download-base <url>`.

Скрипт скачивает `nebula`, `nebula-cert`, `nebula-agent`, systemd-юниты с control plane (`/downloads/*`), устанавливает в `/usr/local/bin` и `/etc/systemd/system`, выполняет enroll, включает и запускает `nebula-agent`. Ключи агента создаются локально, приватный ключ не покидает peer.

### 8.3. Ручная установка

См. раздел **«Установка»** в UI (`/install`) или кратко:

```sh
mkdir -p /tmp/nebula-install && cd /tmp/nebula-install
curl -fsSLO https://neb.xciii.ru/downloads/nebula
curl -fsSLO https://neb.xciii.ru/downloads/nebula-cert
curl -fsSLO https://neb.xciii.ru/downloads/nebula-agent
sudo install -Dm755 nebula nebula-cert nebula-agent /usr/local/bin/

curl -fsSL -o nebula.service https://neb.xciii.ru/downloads/nebula.service
curl -fsSL -o nebula-agent.service https://neb.xciii.ru/downloads/nebula-agent.service
sudo install -Dm644 nebula.service nebula-agent.service /etc/systemd/system/
sudo systemctl daemon-reload

sudo nebula-agent enroll \
  --management https://neb.xciii.ru \
  --setup-key nbsk_... \
  --name laptop-1 \
  --nebula-bin /usr/local/bin/nebula \
  --nebula-cert-bin /usr/local/bin/nebula-cert

sudo systemctl enable --now nebula-agent
```

### 8.4. Lighthouse

Установите агент на хост lighthouse, затем в UI **Peers → Изменить** включите `Lighthouse` и укажите `Lighthouse endpoint` (например `10.11.12.16:4242` или `vpn.example.com:4242`), либо это делает мастер настройки. Агент применит конфиг и перезапустит `nebula` (`am_lighthouse` не reloadable).

### 8.5. Файлы и сервисы peer'а

- `/etc/nebula/ca.crt`, `node.crt`, `node.key` (`0600`), `config.yml`.
- `/var/lib/nebula-agent/agent.json` (`0600`, токен и management URL), `applied.json`.
- systemd: `nebula-agent.service` (агент), `nebula.service` (демон).
- Агент пишет структурированные логи (logfmt) о запуске, получении и применении state, `reload`/`restart` Nebula, DNS/OS-изменениях и ошибках.
- По умолчанию логи агента идут в journald (stderr): `journalctl -u nebula-agent -f`. Логи самого Nebula — `journalctl -u nebula -f`.
- Опционально можно писать в файл с ротацией: в `/var/lib/nebula-agent/agent.json` задать `log_target: "file"`, `log_file`, `log_level`, `log_max_size_mb` (по умолчанию 10), `log_max_files` (по умолчанию 5), либо передать флаги `nebula-agent run --log-target file --log-file /var/log/nebula-agent.log --log-max-size-mb 10 --log-max-files 5` (например, добавив их в `ExecStart` юнита).
- Последние 80 строк лога агент отправляет с heartbeat; админ видит их в UI **Peers → Логи** или через `GET /api/v1/networks/{network_id}/peers/{peer_id}/logs`.
- В режиме `direct` вывод `nebula` пишется в `/var/lib/nebula-agent/nebula.log`.

## 9. Обновления

UI **Обновления** (`/updates`) и API `GET /api/v1/updates` показывают:

- установленную и последнюю версию `nebula`/`nebula-cert` (проверка GitHub Releases);
- версию, размер и SHA-256 пакета `nebula-agent` на control plane;
- статус агентов на peer'ах (`актуально` / `устарел`).

Обновление агента на peer'е одной командой (с проверкой SHA-256, заменой бинарника и перезапуском сервиса):

```sh
curl -fsSL https://neb.xciii.ru/update-agent.sh | sudo bash -s -- \
  --download-base https://neb.xciii.ru/downloads \
  --sha256 <sha256 из UI>
```

На агентах 0.2.0+ доступна команда `sudo nebula-agent update`. Конфиг и ключи peer'а сохраняются.

Control plane-бинарники: замените файлы в `bin/`, пересоберите контейнер (`docker compose up -d --build`) или перезапустите сервис.

## 10. Backup и восстановление

- PostgreSQL: `pg_dump -Fc nebula_meshlight > nebula_meshlight.dump`; восстановление `pg_restore -d nebula_meshlight nebula_meshlight.dump`.
- Обязательно сохраните `.env` (особенно `NEBULA_MASTER_KEY` и `SECRET_KEY`). Без `NEBULA_MASTER_KEY` CA-ключи из БД не расшифровать.
- После восстановления БД выполните `alembic -c backend/alembic.ini upgrade head`.

## 11. Troubleshooting

- **`nebula.service` падает, `journalctl -u nebula`**: чаще всего нет `/dev/net/tun` или неверный конфиг. Проверьте `ls -l /dev/net/tun`; для LXC пробросьте TUN.
- **Агент online, но `agent_status=degraded`**: смотрите `last_error` в карточке peer'а и `journalctl -u nebula-agent`; частые причины — DNS не может забиндиться до появления `nebula0`, `resolvectl` отсутствует, `nft`/`ip` недоступны.
- **Ping не идёт между peer'ами**: Nebula firewall default deny; политики направленные. Для ICMP нужны правила в обе стороны (`A → B` и `B → A`) или политика `any → any`.
- **Ресурс/подсеть недоступна**: проверьте, что создана политика на ресурс/группу ресурсов с нужными proto/ports, и что routing peer перевыпустил сертификат (UI делает это автоматически при сохранении ресурса).
- **GitHub update check недоступен**: на странице обновлений будет предупреждение; локальные версии и обновление агентов работают без GitHub.
- **Первый админ забыт**: `.venv/bin/python backend/scripts/create_admin.py --username admin --update`.

## 12. Проверка после развёртывания

```sh
.venv/bin/python -m pytest -q backend/tests
.venv/bin/alembic -c backend/alembic.ini check
cd agent && go test ./... && go vet ./...
cd ../web && npm run build
```

E2E с реальными бинарниками (нужен root и `/dev/net/tun`):

```sh
sudo .venv/bin/python backend/tests/e2e/agent_e2e.py
```
