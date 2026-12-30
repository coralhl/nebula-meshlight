# Руководство пользователя Nebula Meshlight

## 1. Вход и первый запуск

- Откройте `https://<control-plane>/` (или `http://<host>:8300/`).
- Если администратор ещё не создан, откроется **Мастер первичных настроек** (`/setup`).
- Если администратор уже есть, войдите на `/login`.
- После входа слева выбирается текущая сеть (селектор «Сеть»). Все разделы, привязанные к сети (Peers, Setup keys, Группы, Политики, Ресурсы, Exit nodes, DNS), работают в контексте выбранной сети.
- Язык интерфейса переключается кнопками **RU / EN** (внизу боковой панели, на странице входа и в мастере настроек) и запоминается в браузере. По умолчанию выбирается язык браузера (русский или английский).

### Мастер первичных настроек

Шаги мастера:

1. **Администратор** — создаёт первого пользователя, если пользователей нет; иначе просит войти.
2. **Certificate Authority** — создаёт CA или показывает существующий.
3. **Сеть** — имя, CIDR оверлея, CA, DNS-домен.
4. **Lighthouse** — создаёт setup key, показывает команду enroll, проверяет появившийся peer и назначает его lighthouse (endpoint вида `host:4242`). Шаг можно пропустить.
5. **Настройки** — внешний URL, TTL setup key, интервал опроса, срок сертификата.
6. **Готово** — сводка и переход в панель.

Мастер можно открыть повторно из меню **«Мастер настройки»**.

## 2. Обзор и карта сети

**Обзор** показывает по выбранной сети:

- количество peers online/offline;
- lighthouses и их endpoint;
- relays;
- версию desired state;
- DNS-домен и серверы.

**Карта сети** (`/map`) — SVG-схема:

- узлы peer'ов (lighthouse, relay, обычные);
- discovery-связи с lighthouse;
- политики между peer'ами и к ресурсам;
- ресурсы и exit nodes;
- клик по узлу открывает карточку peer'а справа.

Слои можно включать/выключать чекбоксами.

## 3. CA и сети

### CA (`/cas`)

- Создание CA: имя и срок действия в днях.
- Показывается fingerprint и срок действия. Приватный ключ CA не отображается (хранится зашифрованным).
- Удалить CA можно только если он не используется сетями/peer'ами.

### Сети (`/networks`)

- Создание сети: имя, CIDR оверлея (например `10.100.0.0/16`), CA, DNS-домен (например `office.nebula`).
- Изменение имени и DNS-домена; CIDR и CA неизменяемы после создания.
- В таблице видно количество peer'ов; кнопка **«Состав»** открывает список peer'ов сети:
  - **«Открыть Peers»** — перейти к peer'ам этой сети;
  - **«Подключить peer»** — перейти к Setup keys этой сети;
  - **«Отозвать»** — отозвать peer.
- Peer привязывается к одной сети при enroll; перенести существующего peer'а в другую сеть нельзя — нужен новый IP, сертификат и повторный enroll (новый peer).
- Удалить сеть можно только без активных peer'ов.

## 4. Setup keys и установка peer'ов

### Setup keys (`/setup-keys`)

Поля создания:

- **Имя** — имя самого ключа;
- **Имя peer'а (для команды enroll)** — необязательное имя, которое подставится в команду;
- **Группа по умолчанию** — группа, назначаемая peer'у при enroll;
- **Многоразовый**, максимум использований;
- **Действует до** — пусто = TTL из настроек (по умолчанию 24 часа).

После нажатия «Создать ключ» открывается окно:

- сам ключ (`nbsk_...`) показывается **один раз**;
- поле «Имя peer'а» (можно изменить);
- команда установки одной командой;
- команда только `enroll` (если агент уже установлен);
- кнопки копирования и **«Перейти к установке»** — открывает `/install` с подставленными ключом и именем peer'а.

В таблице ключей:

- колонка **«Использован»** показывает `использовано/лимит`: `0/1`, `1/1`, `2/5`, `1/∞`;
- **Отозвать** — ключ перестаёт работать (peer'ы, уже получившие токен, не страдают);
- у отозванных ключей доступно **Удалить** (навсегда) и общая кнопка **«Удалить отозванные»**.

### Установка (`/install`)

Страница установочного пакета для Linux x86_64:

- поля setup key, имя peer'а, hostname, режим сервиса (`systemd`/`direct`);
- команда установки одной строкой;
- ссылки на скачивание `nebula-agent`, `nebula`, `nebula-cert`, systemd-юнитов;
- пошаговая ручная установка (скачать → установить → юниты → enroll → запустить);
- требования: root, curl, `/dev/net/tun` (в LXC пробросить TUN), UDP 4242 для lighthouse, доступность control plane.

Одна команда выглядит так:

```sh
curl -fsSL https://<control-plane>/install.sh | sudo bash -s -- \
  --management https://<control-plane> \
  --setup-key nbsk_... \
  --name laptop-1
```

Скрипт ставит бинарники и юниты, делает enroll и запускает `nebula-agent`.

## 5. Peers

`/peers` — список peer'ов выбранной сети.

Колонки: имя, сеть, IP, DNS, группы, роли, статус (active/disabled/revoked + online/offline), last seen, срок сертификата.

Действия:

- **Карточка** (или клик по имени) — расширенная карточка:
  - IP, DNS, hostname, группы, роли, статус агента и last error, last seen, state version, lighthouse endpoint;
  - срок и fingerprint сертификата;
  - политики, затрагивающие peer (направление source/dest/source+dest, группы/ресурсы, proto/ports);
  - ресурсы, где peer — routing peer;
  - exit-маршруты, где peer — gateway;
  - маршруты, которые peer получает.
- **Логи** — последние 80 строк лога агента (logfmt): запуск, получение/применение state, reload/restart Nebula, DNS/OS-изменения, ошибки. Кнопка «Обновить» перечитывает лог с control plane. Полный лог на хосте — `journalctl -u nebula-agent` (или файл, если включён file-таргет).
- **ОС/архитектура** — агент 0.7.0+ передаёт в enroll/heartbeat `os`, `arch`, `os_version`, `kernel_version`; они видны бейджем в списке Peers, в карточке peer'а, в обзоре (`by_os`) и в таблице агентов на странице Updates. Старые агенты отображаются как `unknown` до обновления.
- **Изменить**: имя, DNS-имя, группы, роль lighthouse + endpoint, роль relay.
- **Конфиг**: предпросмотр desired state (`nebula_config` и OS-действия).
- **Отключить / Включить** — `disabled` peer получает `403 peer_disabled` от agent API.
- **Сертификат** — перевыпуск с подтверждением (новый срок/группы/unsafe networks; агент получит его при следующем опросе).
- **Токен** — новый agent token (старый перестаёт работать сразу; показывается один раз).
- **Отозвать** — мягкий отзыв: fingerprint попадает в blocklist сети, DNS-записи peer'а удаляются; повторный `enroll` с тем же именем невозможен.
- **Удалить навсегда** — доступно только для отозванного peer'а (кнопка в строке revoked-peer'а). Удаляет запись peer'а и освобождает имя/IP/DNS, но fingerprint сертификата сохраняется в `peer_cert_blocklist` и продолжает попадать в `pki.blocklist` всех peer'ов сети. Если revoked peer ещё используется как routing peer ресурса или gateway маршрута/exit node, удаление вернёт `409 peer_in_use` — сначала удалите или переназначьте зависимые ресурсы/маршруты. Требуется step-up подтверждение; в audit пишется `peer.purge`.

Новый peer создаётся только через `enroll` по setup key. Кнопка **«Подключить peer»** ведёт на Setup keys.

## 6. Группы

`/groups`: CRUD групп peer'ов (имя, описание). Группы попадают в сертификаты и используются в политиках, setup keys, группах распространения. Группа `any` зарезервирована.

Изменение состава группы перевыпускает сертификаты затронутых peer'ов. Удалить группу, используемую в политике/key/маршруте, нельзя.

## 7. Ресурсы и группы ресурсов

`/resources` — доступ к подсетям и IP за routing peer'ами (аналог NetBird Networks).

Создание ресурса:

- **Имя**, описание;
- **Тип**: `CIDR (подсеть)` или `IP (один адрес)`;
- **Адрес**: например `192.168.10.0/24` или `192.168.10.25`. Адрес не должен пересекаться с оверлейной сетью и другими включёнными ресурсами;
- **Routing peer (gateway)** — peer, через которого доступен ресурс;
- **Группы ресурсов** — необязательно;
- **Включён**.

Ресурс сам по себе **не даёт доступ**: нужна политика с назначением на ресурс или его группу ресурсов. Без политики клиенты не получат маршрут, а gateway не откроет `local_cidr`.

Группы ресурсов создаются на той же странице (имя, описание) и используются как назначение политики. Если группа используется в политике, удалить её нельзя.

После создания/изменения/удаления ресурса UI автоматически перевыпускает сертификат routing peer'а (нужен для `unsafeNetworks`). При работе через API перевыпуск нужно вызвать явно: `POST /api/v1/networks/{network_id}/peers/{gateway_id}/reissue-cert`.

### Пример: LAN `192.168.10.0/24` за `gw-lan`

Исходные данные: сеть `10.100.0.0/16`, peer `gw-lan` — `10.100.0.10`, группа клиентов `devs`, нужен доступ только по TCP 5432 и 8080.

**UI:**

1. Resources → создать группу ресурсов `Internal Apps`.
2. Resources → создать ресурс `db-lan`: тип `CIDR`, адрес `192.168.10.0/24`, routing peer `gw-lan`, группа `Internal Apps`.
3. Policies → создать политику: source `devs`, destination `Группа ресурсов` → `Internal Apps`, proto `tcp`, ports `5432, 8080`.

**API:**

```bash
TOKEN='...'
BASE='http://10.11.12.14:8300'
NET_ID=1
GW_ID=10
DEVS_GROUP_ID=2

# 1. Группа ресурсов
curl -sS -X POST "$BASE/api/v1/networks/$NET_ID/resource-groups" \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"name":"Internal Apps"}'

# 2. Ресурс (resource_group_ids — ID созданной группы, здесь 3)
curl -sS -X POST "$BASE/api/v1/networks/$NET_ID/resources" \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "name": "db-lan",
    "kind": "cidr",
    "value": "192.168.10.0/24",
    "via_peer_id": 10,
    "resource_group_ids": [3],
    "enabled": true
  }'

# 3. Политика
curl -sS -X POST "$BASE/api/v1/networks/$NET_ID/policies" \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "name": "devs-to-internal",
    "source_group_id": 2,
    "destination_type": "resource_group",
    "resource_group_id": 3,
    "proto": "tcp",
    "ports": ["5432", "8080"]
  }'

# 4. Перевыпуск сертификата gateway (в UI делается автоматически)
curl -sS -X POST "$BASE/api/v1/networks/$NET_ID/peers/$GW_ID/reissue-cert" \
  -H "Authorization: Bearer $TOKEN"
```

**Что получат агенты:**

- `gw-lan` — правило inbound с `local_cidr`:
  ```yaml
  firewall:
    inbound:
      - port: 8080
        proto: tcp
        group: devs
        local_cidr: 192.168.10.0/24
  ```
- клиенты `devs` — маршрут до ресурса и разрешение только к gateway:
  ```yaml
  tun:
    unsafe_routes:
      - route: 192.168.10.0/24
        via: 10.100.0.10
  firewall:
    outbound:
      - port: 8080
        proto: tcp
        host: gw-lan
  ```

Без политики клиенты не получат маршрут, а gateway не откроет `local_cidr`. Для отдельного адреса используйте `kind: "ip"` и значение вида `192.168.10.25` — в desired state оно станет `192.168.10.25/32`.

### Peer как роутер между двумя локальными сетями (site-to-site)

Сценарий: нужно связать две локальные сети через Nebula без установки агента на каждый хост. Роль роутеров выполняют два Linux-peer'а с агентом NML.

Пример топологии:

- сеть NML `10.100.0.0/16`;
- `gw-a` — overlay IP `10.100.0.10`, LAN IP `192.168.10.2`, за ним LAN A `192.168.10.0/24`;
- `gw-b` — overlay IP `10.100.0.20`, LAN IP `192.168.20.2`, за ним LAN B `192.168.20.0/24`.

#### Требования

- `gw-a` и `gw-b` установлены как обычные Linux-peer'ы NML, активны, агент запущен от root с `/dev/net/tun`.
- На каждом gateway есть прямой интерфейс в своей LAN (адрес из `192.168.10.0/24` / `192.168.20.0/24`).
- Подсети LAN не пересекаются с overlay-сетью NML и между собой.
- Если на gateway включён `ufw`/`firewalld`/`iptables`, разрешите forwarding между LAN-интерфейсом и `nebula0`.
- Агент NML на gateway включает `net.ipv4.ip_forward=1` и таблицу `nftables nebula_gateway`, но **не настраивает** маршруты на физических LAN-роутерах и хостах.

#### Настройка в UI

1. **Groups → Создать группу** `site-gateways`, затем в **Peers → Изменить → Группы** добавьте в неё `gw-a` и `gw-b`. Группа нужна, чтобы firewall на gateway разрешал входящий трафик от сертификатов обоих gateway.
2. Если сертификаты gateway ещё не перевыпускались после смены групп — **Peers → Сертификат** для `gw-a` и `gw-b` (или `POST /api/v1/networks/{id}/peers/{peer_id}/reissue-cert`). После создания ресурсов UI также перевыпустит сертификат routing peer'а автоматически.
3. **Resources**:
   - создать ресурс `lan-a`: тип `CIDR`, значение `192.168.10.0/24`, routing peer `gw-a`;
   - создать ресурс `lan-b`: тип `CIDR`, значение `192.168.20.0/24`, routing peer `gw-b`.
4. **Policies** — нужны две направленные политики:
   - source `site-gateways` → destination `Ресурс` `lan-b` (это позволяет `gw-a` инициировать трафик в LAN B);
   - source `site-gateways` → destination `Ресурс` `lan-a` (это позволяет `gw-b` инициировать трафик в LAN A).
   Для первичной проверки: proto `any`, ports `any`. В продакшене лучше сузить до нужных TCP/UDP-портов и отдельной ICMP-политики.
5. **Маршруты на LAN-хостах/роутерах** (NML их не создаёт):
   - в LAN A добавьте маршрут до `192.168.20.0/24` через LAN IP `gw-a` — `192.168.10.2`;
   - в LAN B добавьте маршрут до `192.168.10.0/24` через LAN IP `gw-b` — `192.168.20.2`.

   Если `gw-a`/`gw-b` уже являются шлюзом по умолчанию для своей LAN, отдельные маршруты на хостах не нужны, но обратный маршрут в другой LAN всё равно должен существовать.

Примеры статических маршрутов:

```sh
# на роутере/хосте LAN A
ip route add 192.168.20.0/24 via 192.168.10.2
# на роутере/хосте LAN B
ip route add 192.168.10.0/24 via 192.168.20.2
```

```powershell
# Windows-хост в LAN A (от администратора)
route -p add 192.168.20.0 mask 255.255.255.0 192.168.10.2
# Windows-хост в LAN B
route -p add 192.168.10.0 mask 255.255.255.0 192.168.20.2
```

#### Через API (кратко)

```bash
# группы site-gateways и peer'ы уже созданы; ID подставьте свои
BASE='http://10.11.12.14:8300'
TOKEN='...'
NET_ID=1
SITE_GROUP_ID=10
GW_A_ID=20
GW_B_ID=21

# 1. Ресурсы
LAN_A=$(curl -sS -X POST "$BASE/api/v1/networks/$NET_ID/resources" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"lan-a","kind":"cidr","value":"192.168.10.0/24","via_peer_id":20,"enabled":true}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')

LAN_B=$(curl -sS -X POST "$BASE/api/v1/networks/$NET_ID/resources" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"lan-b","kind":"cidr","value":"192.168.20.0/24","via_peer_id":21,"enabled":true}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')

# 2. Две направленные политики
curl -sS -X POST "$BASE/api/v1/networks/$NET_ID/policies" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"name\":\"site-to-lan-a\",\"source_group_id\":$SITE_GROUP_ID,\"destination_type\":\"resource\",\"resource_id\":$LAN_A,\"proto\":\"any\",\"ports\":[\"any\"]}"

curl -sS -X POST "$BASE/api/v1/networks/$NET_ID/policies" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"name\":\"site-to-lan-b\",\"source_group_id\":$SITE_GROUP_ID,\"destination_type\":\"resource\",\"resource_id\":$LAN_B,\"proto\":\"any\",\"ports\":[\"any\"]}"

# 3. Перевыпуск сертификатов gateway (UI делает это автоматически)
for ID in $GW_A_ID $GW_B_ID; do
  curl -sS -X POST "$BASE/api/v1/networks/$NET_ID/peers/$ID/reissue-cert" \
    -H "Authorization: Bearer $TOKEN"
done
```

#### Что получат gateway

На `gw-a`:

```yaml
tun:
  unsafe_routes:
    - route: 192.168.20.0/24
      via: 10.100.0.20
firewall:
  inbound:
    - port: any
      proto: any
      group: site-gateways
      local_cidr: 192.168.10.0/24
  outbound:
    - port: any
      proto: any
      host: gw-b
```

В OS-state: `gateway: {enabled: true, routes: ["192.168.10.0/24"]}`. На `gw-b` конфигурация зеркальная.

#### Проверка

1. В **Peers** оба gateway `online`, `agent_status=ok`.
2. В карточке peer → **Конфиг** у `gw-a` видны `unsafe_routes` на `192.168.20.0/24` и inbound-правило с `local_cidr: 192.168.10.0/24`.
3. В логе агента gateway есть `gateway NAT and forwarding enabled`; на хосте `sysctl net.ipv4.ip_forward` = `1`.
4. С хоста в LAN A проверьте доступ к хосту в LAN B по IP (ping/curl/ssh). Для ICMP нужна политика с proto `icmp` или `any`.

#### Ограничения и важные детали

- Firewall Nebula на gateway разрешает трафик по группе сертификата peer'а-отправителя: для LAN-to-LAN это `site-gateways`, а не отдельные хосты LAN. Если нужно ограничить хосты внутри LAN, используйте firewall на самом gateway/LAN-роутере.
- NAT агента NML маскирует трафик **из overlay в LAN**. Для трафика между LAN исходный IP хоста сохраняется, поэтому обратный маршрут на другой стороне обязателен. Если добавить обратные маршруты нельзя, настройте NAT вручную на gateway.
- Windows-агент пока не применяет OS-настройки forwarding/NAT, поэтому gateway для site-to-site должен быть на Linux.
- Мобильные/офисные Nebula-клиенты (peer'ы вне LAN) не получат доступ к LAN автоматически: для них нужна дополнительная политика `source_group → ресурс lan-a/lan-b`.
- NML не настраивает маршруты на физических LAN-роутерах и не поддерживает domain/wildcard-ресурсы; используйте CIDR/IP-ресурсы и обычные статические маршруты.

## 8. Политики

`/policies` — направленные разрешающие правила (default deny у Nebula).

Поля:

- **Source группа** — группа peer'ов или `any`;
- **Тип назначения**:
  - **Peer-группа** (можно `any`) — peer-to-peer доступ;
  - **Ресурс** — доступ к конкретному ресурсу через его gateway;
  - **Группа ресурсов** — доступ ко всем ресурсам группы;
- **Протокол**: `tcp`, `udp`, `icmp`, `any`;
- **Порты** для tcp/udp: через запятую, можно диапазоны (`22, 443, 8000-8100`);
- **Включена**.

Политика направленная: source может инициировать соединение к dest; обратный трафик разрешается conntrack. Чтобы ping работал в обе стороны, нужны либо две политики, либо `any → any` с `icmp`.

В списке можно быстро включить/выключить политику.

Изменение политики bump'ает версию desired state; агенты применяют её при следующем опросе (обычно до ~15 секунд, при `has_update` быстрее).

## 9. Exit nodes

`/routes` (пункт меню «Exit nodes») — исходящий интернет-трафик через выбранный peer.

- Указывается имя, описание, gateway peer, группы распространения (обязательно непустые), включённость.
- На клиентах агент настраивает split-default маршруты через exit peer и policy routing; на exit peer — forwarding/NAT.
- Сертификат exit peer'а получает соответствующие `unsafeNetworks`.
- Подсетевые маршруты вынесены в «Ресурсы».
- На клиентах создаётся таблица маршрутизации `4242` и правила `ip rule`; endpoint'ы lighthouse и exit peer исключаются, чтобы не потерять управляющий трафик.
- Политика для exit node не требуется: сам маршрут открывает forwarding указанным группам.
- Gateway exit node должен быть активным Linux-хостом с выходом в интернет: NAT/forwarding настраиваются через `sysctl` и `nftables`; на Windows OS-настройки сейчас пропускаются.
- На один peer выбирается первый применимый exit-маршрут; несколько одновременных exit node не поддерживаются.

### Пример: интернет через `gw-inet`

Исходные данные: peer `gw-inet` — `10.100.0.20`, группа клиентов `devs` (ID 2).

**UI:** Exit nodes → создать `internet`, via peer `gw-inet`, группы распространения `devs`, включён. UI сам перевыпустит сертификат `gw-inet`.

**API:**

```bash
curl -sS -X POST "$BASE/api/v1/networks/$NET_ID/routes" \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "name": "internet",
    "kind": "exit",
    "cidr": null,
    "via_peer_id": 20,
    "group_ids": [2],
    "enabled": true
  }'

curl -sS -X POST "$BASE/api/v1/networks/$NET_ID/peers/20/reissue-cert" \
  -H "Authorization: Bearer $TOKEN"
```

**Что получат агенты:**

- клиенты `devs`:
  ```yaml
  tun:
    unsafe_routes:
      - route: 0.0.0.0/1
        via: 10.100.0.20
        install: false
      - route: 128.0.0.0/1
        via: 10.100.0.20
        install: false
  firewall:
    outbound:
      - port: any
        proto: any
        host: gw-inet
  ```
  В OS-state: `exit_node: {enabled: true, via: "10.100.0.20", exclude: ["lighthouse.example.com:4242", ...]}`.
- `gw-inet`:
  ```yaml
  firewall:
    inbound:
      - port: any
        proto: any
        group: devs
        local_cidr: 0.0.0.0/0
  ```
  В OS-state: `gateway: {enabled: true, routes: ["0.0.0.0/0"], overlay_cidr: "10.100.0.0/16"}`; агент включает `net.ipv4.ip_forward=1` и nftables `nebula_gateway` с masquerade для overlay.

## 10. DNS

`/dns` — A-записи и алиасы в домене сети.

- DNS-имена peer'ов резолвятся автоматически как `<dns_name>.<dns_domain>`; запись создавать не нужно.
- Дополнительная запись: метка (например `db`), назначение — peer или IPv4-адрес, описание. На выходе FQDN `db.<dns_domain>`.
- Имя не должно конфликтовать с DNS-именами peer'ов и другими записями.
- Для работы DNS у сети должен быть задан DNS-домен; серверы DNS — lighthouses. Клиентские агенты настраивают split DNS через systemd-resolved на Nebula IP lighthouses.

## 11. Сертификаты

`/certificates` — реестр сертификатов peer'ов:

- peer, IP, CA, fingerprint, срок действия, осталось дней;
- статусы: `ok`, `истекает` (≤30 дней), `истёк`, `нет сертификата`, `revoked`;
- фильтр «Требуют внимания»;
- кнопка **«Перевыпустить»** с подтверждением.

## 12. Системные настройки

`/settings`:

**Общие** (хранятся в БД):

- внешний URL control plane — подставляется в команды enroll/установки;
- срок setup key по умолчанию (часы);
- интервал опроса агента (секунды);
- срок сертификата peer'а по умолчанию (дни).

**Секреты и окружение** — можно переопределить в БД (значения из настроек перекрывают `.env`):

- `SECRET_KEY` — хранится зашифрованным, не отображается; смена завершает текущие сессии;
- `ACCESS_TOKEN_EXPIRE_MINUTES`;
- `NEBULA_BIN`, `NEBULA_CERT_BIN`.

У каждого поля бейдж источника `.env` / `настройки`. Кнопка **«Вернуть значения из .env»** сбрасывает переопределения.

Только `.env`: `DATABASE_URL`, `NEBULA_MASTER_KEY`, `SQL_ECHO`.

## 12.1. Резервное копирование и восстановление

`/backup` — экспорт и импорт всего инстанса одним зашифрованным архивом `.nmlbackup`.

Что входит в архив:

- `manifest.json` с версией формата, counts и SHA-256 файлов;
- `data/*.json`: CA-метаданные, сети, peer'ы, группы, политики, маршруты/exit nodes, DNS, ресурсы, setup keys, системные настройки, пользователи, права на сети, TOTP и recovery-коды, приглашения;
- `ca/<id>.crt` и `ca/<id>.key` — сертификат и расшифрованный приватный ключ каждого CA.

Журнал операций (`audit_events`) в архив не входит.

Шифрование:

- архив шифруется парольной фразой (минимум 8 символов) через scrypt → AES-256-GCM;
- парольная фраза не сохраняется, не пишется в audit и не логируется;
- внутри зашифрованного архива секреты хранятся в открытом виде, поэтому сам файл `.nmlbackup` нужно хранить как секрет;
- при импорте ключи CA, TOTP-секреты и `SECRET_KEY` из настроек перешифровываются под текущий `NEBULA_MASTER_KEY`.

### Экспорт

UI: **Бэкап → Скачать резервную копию** → ввести парольную фразу → подтвердить паролем/2FA (step-up) → скачать файл.

API (system_admin + step-up):

```bash
curl -sS -X POST http://10.11.12.14:8300/api/v1/backup/export \
  -H "Authorization: Bearer $TOKEN" \
  -H "X-Step-Up-Token: $STEP_UP" \
  -H 'Content-Type: application/json' \
  -d '{"passphrase":"your-long-passphrase"}' \
  -o nebula-meshlight-backup.nmlbackup
```

### Импорт

Импорт разрешён **только в пустой инстанс**: должен существовать ровно один пользователь — текущий `system_admin`, без CA, сетей, peer'ов, групп, политик, маршрутов, DNS, ресурсов, setup keys и приглашений. UI показывает состояние в блоке «Состояние инстанса».

UI: **Бэкап → Импорт резервной копии** → выбрать `.nmlbackup`, ввести парольную фразу → подтвердить паролем/2FA. После импорта текущие учётные записи заменяются архивными, поэтому сессия завершается — войдите с логином/паролем из восстановленного инстанса (и 2FA, если она была включена).

API (system_admin + step-up):

```bash
curl -sS -X POST http://10.11.12.14:8300/api/v1/backup/import \
  -H "Authorization: Bearer $TOKEN" \
  -H "X-Step-Up-Token: $STEP_UP" \
  -F passphrase='your-long-passphrase' \
  -F file=@nebula-meshlight-backup.nmlbackup
```

`GET /api/v1/backup/status` возвращает counts и признаки `instance_empty` / `can_import`.

Проверка архива включает формат manifest, SHA-256 всех файлов, структуру датасетов и наличие system_admin; неверная парольная фраза или повреждённый архив возвращают ошибку без изменения БД. Импорт выполняется транзакционно: при ошибке данные пустого инстанса сохраняются.

## 13. Обновления

`/updates`:

- версии `nebula`/`nebula-cert`: установленная vs последняя на GitHub Releases, размер, SHA-256;
- пакет `nebula-agent` на control plane: версия, SHA-256, ссылка скачивания;
- статус агентов на peer'ах: актуально / устарел / неизвестно;
- команда обновления агента одной строкой с проверкой SHA-256 и перезапуском сервиса;
- для агентов 0.2.0+ также `sudo nebula-agent update`.

Обновление бинарников control plane делается заменой файлов в `bin/` и пересборкой/перезапуском control plane.

## 14. Журнал операций

`/audit` — лог действий администраторов:

- время, пользователь, действие, объект, сеть, детали;
- фильтр по сети и поиск;
- пишутся вход, операции с CA, сетями, группами, peer'ами, setup keys, политиками, ресурсами, exit nodes, DNS, настройками, enroll агентов.

Секреты (ключи, токены, пароли, сертификаты, значения секретных настроек) в журнал не попадают.

## 15. Типовые сценарии

### Подключить второй peer

1. Peers → «Подключить peer» (или Setup keys).
2. Создать setup key, указать имя peer'а и при желании группу по умолчанию.
3. Нажать «Перейти к установке» и скопировать команду установки.
4. Выполнить её на Linux-хосте с root и `/dev/net/tun`.
5. Через несколько секунд peer появится в Peers со статусом online.

### Разрешить ping между двумя группами

1. Создать группы, назначить их peer'ам (Peers → Изменить → Группы).
2. Создать политики:
   - `group-a → group-b`, proto `icmp`;
   - `group-b → group-a`, proto `icmp` (если ping нужен в обе стороны).
3. Проверить через подключённые хосты или карточку peer'а.

### Открыть доступ к LAN за gateway

1. Resources → создать группу ресурсов (например `Internal Apps`).
2. Создать ресурс `CIDR 192.168.10.0/24`, routing peer — gateway, группа `Internal Apps`.
3. Policies → создать политику: source — нужная группа, destination — `Ресурс` или `Группа ресурсов`, proto/ports.
4. UI сам перевыпустит сертификат gateway; клиенты получат маршрут после применения состояния.
5. Проверить доступ с клиента; без политики трафик блокируется.

### Связать две локальные сети через gateway peer'ы

1. Добавить оба gateway в группу `site-gateways` и при необходимости перевыпустить им сертификаты.
2. Создать два ресурса: LAN A через `gw-a`, LAN B через `gw-b`.
3. Создать две политики `site-gateways → ресурс LAN A` и `site-gateways → ресурс LAN B`.
4. Добавить на LAN-роутерах/хостах статические маршруты на чужую подсеть через LAN IP соответствующего gateway.
5. Проверить доступ с хоста LAN A к хосту LAN B. Подробно — в разделе 7, «Peer как роутер между двумя локальными сетями».

### Настроить DNS-алиас

1. Networks → убедиться, что у сети задан DNS-домен.
2. DNS → создать запись `db` → peer или IP.
3. С клиента: `dig @<nebula_ip_lighthouse> db.<domain>`; при настроенном systemd-resolved — обычное имя `db.<domain>`.

## 16. Ограничения

- Peer принадлежит одной сети; мульти-оверлеи на одном агенте не поддерживаются.
- Политики задаются для групп/ресурсов/групп ресурсов, не для отдельного peer'а напрямую (используйте группу из одного peer'а).
- Plaintext setup key и agent token показываются один раз; при потере ключа создайте новый, при потере токена перевыпустите.
- Одновременное автообновление всех агентов не реализовано: обновление запускается одной командой на peer'е, а UI показывает список отстающих.
- Domain/wildcard-ресурсы (DNS через routing peer) пока не поддерживаются; используйте DNS-записи и CIDR/IP-ресурсы.
- Exit node как gateway требует Linux-агент; на Windows агент пока не настраивает forwarding/NAT.
- На один peer применяется один exit-маршрут (первый применимый); одновременные несколько exit node не поддерживаются.
