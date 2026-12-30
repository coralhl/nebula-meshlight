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

- `systemd` (по умолчанию): агент управляет `nebula.service` через `systemctl`.
- `direct`: агент сам запускает `nebula` как дочерний процесс (контейнеры, netns, тесты).

```sh
nebula-agent enroll ... --service-mode direct
nebula-agent run --data-dir /var/lib/nebula-agent
```

## Проверка

```sh
cd agent && go test ./...
```

Полный E2E с реальными бинарниками: `backend/tests/e2e/agent_e2e.py` (нужен root и `/dev/net/tun`).
