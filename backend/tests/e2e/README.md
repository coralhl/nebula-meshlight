# E2E тест агента

`agent_e2e.py` проверяет агента с реальными бинарниками `nebula` и `nebula-cert`:
lighthouse + два peer'а в отдельных network namespaces, policy deny/allow,
DNS на lighthouse и subnet route через gateway.

Требования к хосту:

- root;
- Linux network namespaces (`ip netns`);
- `/dev/net/tun`;
- утилиты `ip`, `nft`, `dig`, `sysctl`;
- PostgreSQL из `.env` и собранные `bin/nebula-agent`, `bin/nebula`, `bin/nebula-cert`.

Запуск из корня проекта:

```sh
sudo .venv/bin/python backend/tests/e2e/agent_e2e.py
```

Скрипт сам создаёт и удаляет bridge, netns, тестовые записи в БД и временные
конфиги. Если `/dev/net/tun` недоступен, скрипт завершается с `SKIP`.
