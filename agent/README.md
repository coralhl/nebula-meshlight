# Nebula Agent

Go-агент для управления peer'ами Nebula из Nebula Meshlight (`nebula-meshlight`).

## Сборка

```sh
cd agent
go build -o ../bin/nebula-agent ./cmd/nebula-agent
```

## Установка (systemd)

```sh
sudo agent/systemd/install.sh
sudo nebula-agent enroll \
  --management https://control.example.com:8300 \
  --setup-key nbsk_... \
  --name laptop-1
sudo systemctl enable --now nebula-agent
```

Юниты: `agent/systemd/nebula.service`, `agent/systemd/nebula-agent.service`.

## Режимы сервиса

- `systemd` (по умолчанию на Linux): агент управляет `nebula.service` через `systemctl`.
- `direct`: агент сам запускает `nebula` как дочерний процесс (контейнеры, netns, тесты).
- На Windows используется `direct`; агент может работать как служба Windows (`NebulaMeshlightAgent`).

```sh
nebula-agent enroll ... --service-mode direct
nebula-agent run --data-dir /var/lib/nebula-agent
```

Флаг `nebula-agent run --service-mode direct` позволяет переопределить режим без изменения `agent.json` (используется в Docker-образе).

## Docker

Образ публикуется в Docker Hub как `coralhl/nebula-meshlight-agent` для `linux/amd64` и `linux/arm64`. Внутри уже есть `nebula`, `nebula-cert` и агент.

Пример `deploy/agent/compose.yaml`:

```sh
cd deploy/agent
docker compose run --rm nebula-agent enroll \
  --management https://control.example.com:8300 \
  --setup-key nbsk_... \
  --name peer-name \
  --service-mode direct
docker compose up -d
```

Параметры контейнера:

- `network_mode: host` — overlay-интерфейс и маршруты видны хосту;
- `/dev/net/tun`, `NET_ADMIN`, `NET_RAW`;
- bind-каталоги `./data:/var/lib/nebula-agent` и `./config:/etc/nebula`;
- логи идут в stderr контейнера (`docker logs`).

Для lighthouse в контейнере дополнительно пробросьте UDP-порт Nebula (4242) на хост.

## Windows

В GitHub Release для тега `v*` публикуется:

- `nebula-agent-windows-amd64.exe` — отдельный бинарник;
- `nebula-meshlight-agent-windows-amd64.zip` — комплект: `nebula-agent.exe`, `nebula.exe`, `nebula-cert.exe`, `wintun.dll`, `install.ps1`, `uninstall.ps1`.

Установка из распакованного архива в PowerShell от имени администратора:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 `
  -Management https://control.example.com:8300 `
  -SetupKey nbsk_... `
  -Name laptop-1
```

Скрипт:

- копирует бинарники и `wintun.dll` в `C:\Program Files\NebulaMeshlight`;
- создаёт `C:\ProgramData\NebulaMeshlight\{agent,nebula}` с ACL только для `SYSTEM` и администраторов;
- выполняет `enroll` с режимом `direct`;
- регистрирует и запускает службу `NebulaMeshlightAgent` с автозапуском и перезапуском при сбое.

Лог агента: `C:\ProgramData\NebulaMeshlight\agent\agent.log`.

Ограничения текущей версии для Windows:

- Linux-настройки ОС (systemd-resolved, nftables/NAT для gateway и exit node, policy routing) не применяются; поддержаны конфиг Nebula, сертификаты, политики, `unsafe_routes` и heartbeat;
- `nebula-agent update` на Windows не поддерживается: обновите архив и повторно запустите `install.ps1` (enroll будет пропущен, если `agent.json` уже есть);
- для удаления службы используйте `uninstall.ps1` (данные и конфиг сохраняются, `-RemoveData` удаляет их).

## Проверка

```sh
cd agent && go test ./...
```

Полный E2E с реальными бинарниками: `backend/tests/e2e/agent_e2e.py` (нужен root и `/dev/net/tun`).
