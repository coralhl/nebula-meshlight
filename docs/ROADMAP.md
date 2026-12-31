# Nebula Meshlight — план развития (п.3)

Дорожная карта улучшений: самовосстановление агента, наблюдаемость, доступы, бэкапы и управляемые обновления.

## Принципы

- Baseline-миграция `0001_initial_schema` не редактируется; каждая фича добавляет новую additive-миграцию (`0002_*`, `0003_*`, ...).
- Изменения API обратно совместимы с агентами предыдущих версий: новые поля heartbeat/state опциональны.
- Агентские изменения выходят отдельным релизом (`v0.4.0` и далее); сервер обновляется через Dockhand-стек на `10.11.12.14`.
- Для каждого этапа: тесты → миграция → backend → агент/UI → проверка на стенде → документация и i18n.
- Секреты не попадают в логи, audit events и сообщения об ошибках.

## 3.1. Автопродление сертификатов (готово)

- **Модель:** `nodes.cert_renew_at` (timezone-aware, index), миграция `0002_cert_renewal` с backfill по `valid_until` и `peer_cert_valid_days`.
- **Расчёт:** `renew_at = issued_at + lifetime * (2/3 + jitter)`, jitter ±7.5% срока, ограничение `0.5..0.9`.
- **Продление:** `maybe_renew_peer_certificate()` вызывается в `get_state` и `heartbeat`; блокировка строки peer, пропуск revoked/disabled, bump `state_version`, audit `peer.cert_auto_renew`, backoff 10 минут при ошибке CA/подписи.
- **Агент:** применяет новый сертификат через reload Nebula; логирует `certificate renewed`.
- **UI:** поле «Автопродление» в карточке peer.
- **Тесты:** расчёт/jitter, продление по state/heartbeat, отсутствие продления до срока, revoked/disabled, ошибка подписи и backoff.

## 3.2. Drift detection на агенте (готово)

- **Агент:** манифест `<data-dir>/applied_files.json` (sha256 `config.yml`, `ca.crt`, `node.crt`, версия/хеш state). Проверка перед каждым `Step`, включая ответ 304.
- При расхождении: лог `drift detected`, сброс ETag, повторный fetch/apply, `drift reverted`; ошибка apply → `degraded` + backoff; отсутствие/изменение `node.key` — сообщать без попытки восстановления.
- **Backend:** миграция `0003_drift` (`drift_detected`, `drift_files`, `last_drift_at`), поля heartbeat и `PeerOut`.
- **UI:** бейдж/иконка drift в Peers и карточке peer.
- **Тесты:** tamper/missing config, восстановление, отсутствие манифеста у старого агента, heartbeat-поля.

## 3.3. Reachability и offline-статус (готово)

- **Модель:** миграция `0004_reachability` (`checkin_interval_seconds`, `lighthouse_reachable`, `lighthouse_checked_at`).
- **Backend:** единый `presence.py` (`active/idle/offline/re-enroll/unknown`); интервал из heartbeat/настроек; свежий lighthouse ping переводит в active; `peer_reachability` принимается только от lighthouse своей сети; `PeerOut`/`NetworkStatus` используют presence.
- **Агент:** heartbeat отдаёт `checkin_interval_seconds`; lighthouse получает `probe_targets` в state и раз в 30 сек пингует peer'ов (Go raw ICMP, timeout 1с, параллелизм 8–16), отправляет `peer_reachability`; firewall получает точечные ICMP-правила lighthouse↔peer.
- **UI:** статусы `active/idle/offline/re-enroll` в Peers, карте и обзоре; lighthouse ping в карточке peer; RU/EN.
- **Тесты:** state-машина presence, валидация heartbeat, Go prober с injectable ICMP, e2e при наличии root.

## 3.4. RBAC, приглашения, 2FA

### 3.4a Роли и приглашения (готово)
- Миграция `0005_rbac`: роли `system_admin/network_admin/viewer`, `user_network_permissions`, `invitations`.
- Зависимости FastAPI для ролей и сетей; приглашения с одноразовым токеном (хранится хешем), accept-страница, UI Users/Invitations.

### 3.4b TOTP и step-up reauth (готово)
- Миграция `0006_totp`: `user_totp`, `user_recovery_codes`; `pyotp` с фиксацией версии, секрет шифруется `NEBULA_MASTER_KEY`.
- Двухшаговый логин (`mfa_required` + pending-token → `/api/auth/2fa/verify`), recovery codes.
- Step-up reauth (короткоживущий токен) для удаления сети/CA, отзыва peer, ротации токена, смены секретов, export/import.

## 3.5. Зашифрованный экспорт/импорт инстанса (готово)

- Архив: `manifest.json`, `data/*.json`, CA-сертификат и расшифрованные ключи CA.
- Шифрование passphrase → scrypt → AES-256-GCM (`cryptography`), passphrase не логируется.
- API `system_admin` + reauth: status/export/import; импорт только в пустой инстанс, перешифровка секретов под текущий `NEBULA_MASTER_KEY`.
- UI Backup; тесты round-trip, неверный пароль, повреждённый архив, непустая БД.

## 3.6. Staged-обновления агентов (готово)

1. Подписанный манифест релиза (Ed25519, SHA-256, версия/архитектура; публичный ключ в агенте; last-good бинарь и откат).
2. Rollout в control plane: целевая версия, группа/процент canary, авто-пауза при ошибках; heartbeat сообщает версию/OS/arch (поля из 3.7c).
3. UI Updates: запуск rollout, прогресс, пауза/откат.
4. Опционально окно обновления.

### 3.7c. Передача ОС и архитектуры агентом (готово)

- **Агент:** при enroll и каждом heartbeat передавать `os` (`linux`/`windows`), `arch` (`amd64`/`arm64` и др.), версию/дистрибутив ОС (`os_version`, например `Ubuntu 24.04` / `Windows 11`) и ядро/сборку; сбор через `runtime.GOOS`/`runtime.GOARCH` и ОС-специфичные источники (`/etc/os-release`, Windows registry/API) с безопасным fallback. Поля опциональны для совместимости со старыми агентами.
- **Backend:** миграция `0008_agent_os` (`nodes.os`, `nodes.arch`, `nodes.os_version`, `nodes.kernel_version`); прием и валидация полей в `EnrollRequest` и `HeartbeatRequest`; сохранение в `crud/agent.py`; отдача в `PeerOut` и `NetworkStatus`; не сбрасывать значения при heartbeat без новых полей.
- **UI:** ОС/архитектура/версия в карточке peer'а, бейдж платформы в списке Peers и фильтр по ОС; отображение в Updates для выбора нужного артефакта.
- **Зачем:** корректный выбор артефактов в 3.6 (Linux/Windows, amd64/arm64, GUI/headless), диагностика платформозависимых проблем, аудит парка хостов.
- **Тесты:** Go-коллектор с инъекцией источника, backward-compatible enroll/heartbeat без полей, миграция/бэкфилл, API/UI-поля.

## 3.8. MCP-сервер для управления Nebula Meshlight (готово)

Отдельный MCP-сервер `nebula-meshlight-mcp`, через который AI-клиенты (Claude Desktop, Cursor, OpenCode и другие MCP-совместимые приложения) управляют control plane через штатный API NML.

### 3.8a. Аутентификация и read-only инструменты
- **API-токены NML:** хешированные при хранении, привязка к пользователю, роли и доступным сетям, срок действия, отзыв; аудит использования; без хранения plaintext после создания.
- **Transport:** `stdio` для локального запуска и Streamable HTTP для удалённого/контейнерного варианта; авторизация Bearer-токеном NML, без обхода RBAC и step-up.
- **Read-only tools:** сети и статусы, peer'ы и presence/drift, группы, политики, ресурсы, exit nodes, DNS, сертификаты, setup keys (без секретов), обновления, audit events, статус backup.
- **MCP resources:** обзор сети, карточка peer'а, desired state без приватных ключей, документация NML (ресурсы/exit nodes/site-to-site).
- **Безопасность:** никогда не возвращать `node.key`, пароли, TOTP-секреты, recovery-коды, raw agent/setup tokens и содержимое backup-архивов; редактировать чувствительные поля в логах.

### 3.8b. Write-инструменты с подтверждением
- Создание/изменение peers (группы, роли, DNS), групп, политик, ресурсов, exit nodes, DNS-записей, setup keys, приглашений.
- **Dry-run/предпросмотр:** для изменений, влияющих на desired state, показывает diff/план до применения.
- **Опасные операции** (удаление сети/CA, отзыв peer'а, ротация токена, смена секретов, импорт backup, управление пользователями): только при явном подтверждении пользователя; требуют step-up-токен, который MCP не получает и не хранит автоматически — операция возвращает инструкцию/ссылку на подтверждение в UI либо выполняется только после отдельного шага reauth.
- **Идемпотентность и ошибки:** структурированные ошибки API NML, понятные MCP tool results, без утечки секретов.
- **Аудит:** действия через MCP помечаются источником (`X-NML-Source: mcp` → `details.source = "mcp"`); токен хранится только хешем и обновляет `last_used_at`.

### 3.8c. Упаковка, клиенты и тесты
- Docker-образ `coralhl/nebula-meshlight-mcp` (stdio/HTTP), пример конфигурации клиента MCP и документация в `docs/MCP.md`.
- **Тесты:** протокол MCP (`initialize`, `tools/list`, `tools/call`), матрица доступа `system_admin/network_admin/viewer`, ограничение по сетям, редактирование секретов, dry-run, safety для опасных операций, интеграция с реальным FastAPI NML.
- **UI:** раздел «API-токены» в Security/Users и отображение MCP-действий в журнале аудита.

## Порядок

1. `v0.4.0`: 3.1 + 3.2 + 3.3 (backward-compatible backend + новый агент) — готово.
2. 3.4a RBAC/приглашения → 3.4b TOTP/reauth — готово.
3. 3.5 Backup/export/import — готово.
4. 3.7a Docker/Windows headless — готово (`v0.5.0`).
5. 3.7b GUI-компаньон (Fyne) — готово (проверено на EndeavourOS).
6. 3.8 MCP-сервер управления NML — готово (3.8a/3.8b/3.8c).
7. 3.7c Передача ОС/архитектуры агентом — готово (нужна для платформенных обновлений 3.6).
8. 3.6 Signed releases + staged rollout (включая Windows self-update) — готово.

## Улучшения функциональности и UX (предложения от 2026-12-31)

Все 7 пунктов реализованы в рабочем дереве и проверены локально 2026-12-31. На момент записи изменения **не закоммичены и на боевой стенд `10.11.12.14` не выкачаны**.

Проверка: `pytest -q backend/tests mcp-server/tests` — 122 passed (добавлены файлы `test_audit_filters.py`, `test_rollout_preview.py`, `test_policy_preview.py`, `test_install_platforms.py`); `npm run build` (tsc + Vite) — OK; сквозной прогон в браузере Playwright на отдельном локальном FastAPI-стенде с production-бандлом `frontend/dist` (SQLite, 249 peer'ов в сети, 232 события журнала, подписанный тестовый релиз `0.9.0`) и проверка 375px.

### Высокий приоритет

1. **Полная загрузка больших списков — готово.** В `frontend/src/api.ts` добавлен `fetchAllPages`: `listPeers`, `listGroups`, `listSetupKeys`, `listPolicies`, `listResources`, `listResourceGroups`, `listRoutes`, `listDnsRecords`, `listCas`, `listNetworks` запрашивают страницы по `limit=200`/`offset` до получения всех записей (защитный потолок 200 000 записей). Фильтры и карта работают по полному набору. Проверено вживую: клиент запросил `offset=0` и `offset=200`, таблица Peers и SVG-карта показали все 249 peer'ов.

   **Файлы:** `frontend/src/api.ts` и страницы списков.

2. **Предпросмотр получателей rollout — готово.** Добавлен `POST /api/v1/updates/rollouts/preview` (без записи в БД и без step-up): область (сеть/группа, согласованная с созданием), кандидаты с версиями и платформами, `candidate_count`, `canary_count`, `unsupported_count`, `previous_release_version`, предупреждение о существующем активном rollout. В `UpdatesPage` под формой живой предпросмотр с таблицей кандидатов; кнопка «Проверить и запустить rollout» открывает модальное подтверждение со свежим запросом перед step-up. Область по умолчанию — текущая выбранная сеть (раньше «Все сети»), «Все сети» доступно явно. Проверено вживую, включая отмену (0 созданных rollout) и реальный запуск со step-up.

   **Файлы:** `backend/app/schemas/updates.py`, `crud/rollouts.py`, `routers/v1/updates.py`, `frontend/src/pages/UpdatesPage.tsx`, `api.ts`, `types.ts`.

3. **Серверные фильтры журнала — готово.** `GET /api/v1/audit-events` принимает `q` (регистронезависимый поиск по пользователю, действию, типу объекта и JSON деталей с экранированием LIKE-спецсимволов), `changes_only` (исключает `auth.login` и `auth.step_up`), `date_from`, `date_to` (инклюзивно; инвертированный период отклоняется 422 `invalid_date_range`), плюс прежние `network_id`, `action`, `object_type`, `username`. Все фильтры применяются до `count()` и `offset/limit`. Добавлен `GET /api/v1/audit-events/filters` со списками значений для выпадающих списков. В `AuditPage` — фильтры по сети, пользователю, локализованному действию, типу объекта, периоду, чекбокс и поиск с debounce 350 мс. Проверено вживую: листание `Вперёд`/`Назад` по 100 строк, `total` UI совпадает с API для всех фильтров.

   **Файлы:** `backend/app/crud/audit.py`, `routers/v1/audit.py`, `frontend/src/pages/AuditPage.tsx`, `api.ts`.

### Средний приоритет

4. **Очередь проблем и фильтры peer'ов — готово.** Общие правила вынесены в `frontend/src/peerAttention.ts` (офлайн, ошибки агента, drift, истечение/просрочка сертификата за 30 дней). На Overview добавлен блок «Требует внимания» с категориями-счётчиками и списком затронутых peer'ов; клики ведут в `/peers` с фильтром или сразу в карточку (`?open=<id>`). В `Peers` добавлены фильтры по доступности, группе, роли, проблемам (быстрые кнопки), сброс, счётчик «Найдено X из Y», подсветка сертификатов; фильтры синхронизируются с query-параметрами URL. Проверено вживую.

   **Файлы:** `frontend/src/peerAttention.ts`, `pages/OverviewPage.tsx`, `pages/PeersPage.tsx`, `styles.css`.

5. **Установка для доступных платформ — готово.** Публичный `GET /install/platforms` сообщает наличие пакетных файлов Linux amd64 и только физически существующие на диске артефакты зарегистрированных релизов; полный Windows-пакет `nebula-meshlight-agent-windows-amd64.zip` отдаётся через `GET /downloads/windows-bundle/{version}` с SHA-256. `install.sh` оставлен с защитой `linux/amd64`. На `InstallPage` выбор платформы предлагает только доступные варианты (Linux amd64 одной командой и/или подписанный бинарник, Linux arm64 подписанный агент при уже установленных `nebula`/`nebula-cert`, Windows x86_64 через zip-пакет и `install.ps1` в PowerShell с проверкой SHA-256). Все пользовательские значения в bash/PowerShell экранируются (`shQuote`/`psQuote`). Проверено вживую, включая скрытие недоступных опций.

   **Файлы:** `backend/app/routers/install.py`, `frontend/src/pages/InstallPage.tsx`.

6. **Предпросмотр влияния политики — готово.** Добавлен `POST /api/v1/networks/{network_id}/policies/preview` (`require_network_read`, чистая симуляция в памяти без commit/flush и без смены `state_version`): разрешённые направленные пары «источник → peer/ресурс» сравниваются до и после изменения, поэтому пара, которую продолжает разрешать другая политика, не попадает в удаляемые. `PoliciesPage` показывает окно подтверждения с диффом перед созданием, сохранением и удалением; кнопка «Показать на карте» открывает карту с зелёными/красными пунктирными линиями новых/удаляемых связей. Для защиты браузера списки в модалке ограничены 200 строками с пометкой, на карте — 2000 линиями каждого типа. Проверено вживую (создание, отмена, сохранение, редактирование, удаление, наложение 6 связей на карте).

   **Файлы:** `backend/app/schemas/policy.py`, `crud/policies.py`, `routers/v1/policies.py`, `frontend/src/pages/PoliciesPage.tsx`, `pages/MapPage.tsx`, `api.ts`, `types.ts`, `styles.css`.

7. **Разрешение vs связность на карте и поиск peer'а — готово.** Подзаголовок, легенда («Разрешено политикой») и карточка связи явно указывают, что рёбра показывают настроенное разрешение по группам, а не измеренную связность. Добавлен поиск peer'а (имя, IP, DNS, hostname) с выпадающими результатами, `Enter` и центрированием карты на выбранном узле с открытием карточки; подсветка совпадений; `Esc` закрывает фильтры, предпросмотр и карточки. Выбор узла/поиска скрывает попап предпросмотра политики. Проверено вживую, в том числе поиск peer'а за пределами первых 200 записей.

   **Файлы:** `frontend/src/pages/MapPage.tsx`, `frontend/src/styles.css`.

Дополнительно по результатам мобильной проверки 375px: таблицы `PoliciesPage` и групп ресурсов в `ResourcesPage` обёрнуты в `.table-wrap`, горизонтальное переполнение страницы устранено. `docs/USER_GUIDE.md` обновлён под новые сценарии.

## Риски и меры

- Двойное продление сертификата → row lock + повторная проверка.
- Ошибка CA/подписи → текущий сертификат не меняется, backoff, audit/лог.
- Ложный drift → манифест пишется после успешного Apply, атомарные записи, игнор `.tmp-*`.
- ICMP заблокирован firewall/нет прав → явные ICMP-правила, `CAP_NET_RAW` в lighthouse-контейнере, проверка на стенде.
- Часовые пояса → timezone-aware UTC + helper нормализации.
- Блокировка админа при 2FA → recovery codes, CLI-сброс, rate-limit.
- Утечка секретов при экспорте → passphrase только в памяти запроса, шифрование до записи, проверка audit/логов.
- «Кирпич» агента при обновлении → подпись, SHA-256, last-good, canary-пауза, ручной rollback.
