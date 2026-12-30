# MCP-сервер Nebula Meshlight

`nebula-meshlight-mcp` — отдельный MCP-сервер, через который MCP-совместимые клиенты (Claude Desktop, Cursor, OpenCode и другие) читают состояние и управляют Nebula Meshlight через штатный REST API NML.

## 1. API-токен

1. Войдите в NML UI → **Безопасность → API-токены**.
2. Создайте токен (имя и срок действия). Подтвердите действие паролем/2FA (step-up).
3. Скопируйте `nml_pat_...` — plaintext показывается один раз.
4. Токен привязан к пользователю и наследует его роль (`system_admin`/`network_admin`/`viewer`) и доступные сети. Отзыв токена сразу запрещает его использование; `last_used_at` обновляется при каждом запросе.

Токен передаётся в MCP-сервер через `NML_API_TOKEN`; в логах MCP и audit-событиях он не публикуется.

## 2. Запуск

### stdio (локально / Docker)

```sh
export NML_URL=http://10.11.12.14:8300
export NML_API_TOKEN=nml_pat_...
export NML_MCP_ENABLE_WRITES=0   # 1 — включить write-tools
PYTHONPATH=mcp-server python -m nebula_meshlight_mcp
```

Пример конфигурации MCP-клиента:

```json
{
  "mcpServers": {
    "nebula-meshlight": {
      "command": "docker",
      "args": [
        "run", "--rm", "-i",
        "-e", "NML_MCP_TRANSPORT=stdio",
        "-e", "NML_URL",
        "-e", "NML_API_TOKEN",
        "-e", "NML_MCP_ENABLE_WRITES",
        "coralhl/nebula-meshlight-mcp:latest"
      ],
      "env": {
        "NML_URL": "http://10.11.12.14:8300",
        "NML_API_TOKEN": "nml_pat_...",
        "NML_MCP_ENABLE_WRITES": "0"
      }
    }
  }
}
```

### Streamable HTTP

```sh
docker run --rm -p 127.0.0.1:8765:8765 \
  -e NML_URL=http://10.11.12.14:8300 \
  -e NML_API_TOKEN=nml_pat_... \
  -e NML_MCP_ENABLE_WRITES=0 \
  -e NML_MCP_HTTP_TOKEN=separate-http-token \
  coralhl/nebula-meshlight-mcp:latest
```

Переменные окружения:

- `NML_URL` — адрес control plane (обязательно);
- `NML_API_TOKEN` — API-токен (обязательно);
- `NML_MCP_TRANSPORT` — `stdio` (по умолчанию) или `streamable-http`;
- `NML_MCP_HOST` / `NML_MCP_PORT` / `NML_MCP_PATH` — для HTTP (по умолчанию `127.0.0.1:8765`, `/mcp`);
- `NML_MCP_HTTP_TOKEN` — Bearer-токен для входящих HTTP-запросов к MCP (по умолчанию равен `NML_API_TOKEN`); клиент отправляет `Authorization: Bearer ...`;
- `NML_MCP_ENABLE_WRITES` — `1`/`true` включает write-tools; по умолчанию read-only.

Для удалённого HTTP-доступа ставьте MCP за reverse proxy с TLS.

## 2.1. Сервис в Docker Compose stack

В `deploy/stack/compose.yaml` добавлен сервис `mcp`:

- образ `coralhl/nebula-meshlight-mcp:latest` (`MCP_IMAGE`);
- подключение к `app` внутри compose-сети: `NML_URL=http://app:8300`;
- `NML_MCP_TRANSPORT=streamable-http`, порт `127.0.0.1:8765` по умолчанию (`MCP_BIND`, `MCP_PORT`);
- `NML_MCP_ENABLE_WRITES` по умолчанию `0` (read-only);
- входящий Bearer-токен: `MCP_HTTP_TOKEN`, если не задан — используется `MCP_API_TOKEN`.

Перед запуском создайте токен в UI (**Безопасность → API-токены**) и добавьте в `.env` рядом с compose:

```sh
MCP_API_TOKEN=nml_pat_...
# опционально:
# MCP_ENABLE_WRITES=0
# MCP_HTTP_TOKEN=отдельный-токен-для-входящих-запросов
# MCP_BIND=127.0.0.1
# MCP_PORT=8765
```

Затем `docker compose up -d mcp`. URL MCP-клиента: `http://127.0.0.1:8765/mcp`, заголовок `Authorization: Bearer <MCP_HTTP_TOKEN или MCP_API_TOKEN>`.

Для внешнего доступа не открывайте порт напрямую: поставьте MCP за reverse proxy с TLS и отдельным `MCP_HTTP_TOKEN`.

## 3. Read-only tools (3.8a)

`get_current_user`, `list_networks`, `get_network_status`, `list_peers`, `get_peer`, `get_peer_config`, `get_peer_logs`, `list_groups`, `list_policies`, `list_resources`, `list_resource_groups`, `list_routes`, `list_dns_records`, `list_setup_keys`, `get_updates`, `list_audit_events`, `get_backup_status`, `list_users`, `list_invitations`.

MCP resources:

- `nml://docs/reference` — краткая справка и правила безопасности;
- `nml://network/{network_id}/overview` — обзор сети (статусы, peer'ы, ОС);
- `nml://network/{network_id}/peer/{peer_id}` — карточка peer'а без секретов;
- `nml://network/{network_id}/peer/{peer_id}/desired-state` — desired state без приватного ключа и сертификатов.

Секреты (`node.key`, пароли, TOTP/recovery, raw agent/setup tokens, содержимое backup) не возвращаются.

## 4. Write tools (3.8b)

Включаются `NML_MCP_ENABLE_WRITES=1`. Каждый write-tool поддерживает двухшаговый режим:

1. `dry_run=true` — возвращает метод, путь, JSON body и follow-up шаги без изменения NML;
2. `confirm=true` — выполняет запрос. Без `dry_run` и без `confirm` tool возвращает ошибку.

Доступные инструменты: `create_group`, `update_group`, `create_resource_group`, `create_policy`, `update_policy`, `create_resource`, `update_resource`, `create_exit_node`, `create_dns_record`, `update_dns_record`, `update_peer`, `disable_peer`, `enable_peer`.

`create_resource`/`update_resource`/`create_exit_node` автоматически перевыпускают сертификат routing/gateway peer'а.

Намеренно **не** выставляются операции, требующие step-up или возвращающие секреты: удаление сети/CA, отзыв/удаление peer'а, ротация токена, настройки секретов, backup import, создание setup key/приглашений, управление пользователями. Для них используйте UI с подтверждением паролем/2FA.

Все запросы MCP идут с заголовком `X-NML-Source: mcp`; audit-события, созданные через MCP, содержат `source: mcp`.

## 5. Сборка и тесты

```sh
.venv/bin/pip install -r mcp-server/requirements.txt
.venv/bin/python -m pytest -q mcp-server/tests

docker build -f Dockerfile.mcp -t coralhl/nebula-meshlight-mcp:test .
```
