# Подписанные релизы агентов и staged rollout (3.6)

## Подпись релиза

Публичный ключ Ed25519 встроен в агент (`agent/internal/selfupdate/manifest.go`, переменная `releasePublicKeyBase64`) и в backend (`backend/app/utils/release_manifest.py`). Приватный ключ в репозиторий не попадает: он хранится в GitHub Actions secret `RELEASE_SIGNING_KEY` (base64 raw seed, 32 байта).

Сгенерировать новую пару ключей и загрузить secret (значение ключа не печатается):

```sh
python3 scripts/generate_agent_release_key.py
gh secret set RELEASE_SIGNING_KEY -R coralhl/nebula-meshlight < ~/.config/nebula-meshlight/release-signing-ed25519.key
```

После генерации замените публичный ключ в `DEFAULT_RELEASE_PUBLIC_KEY` / `DefaultReleasePublicKey` или переопределите его через `NML_RELEASE_PUBLIC_KEY` на backend и `-ldflags "-X nebula-meshlight/agent/internal/selfupdate.releasePublicKeyBase64=..."` при сборке агента.

Workflow `.github/workflows/release-agent.yml` при теге `v*`:

1. собирает `nebula-agent-linux-amd64`, `nebula-agent-linux-arm64`, `nebula-agent-windows-amd64.exe`;
2. запускает `scripts/sign_agent_release.py` — формирует `manifest.json` (schema 1, версия, `published_at`, артефакты с `os`, `arch`, `filename`, `sha256`, `size`) и подпись Ed25519 `manifest.json.signature`;
3. прикладывает `manifest.json` и `manifest.json.signature` к GitHub Release вместе с бинарниками.

Пример ручной подписи локального каталога `dist/`:

```sh
python3 scripts/sign_agent_release.py \
  --version 0.8.0 \
  --dist dist \
  --key-file ~/.config/nebula-meshlight/release-signing-ed25519.key
```

## Публикация на control plane

Control plane читает релизы из каталога `NML_RELEASES_DIR` (в Docker-стеке `/app/releases`, хост-каталог задаётся `RELEASES_PATH`). Для каждого релиза нужен подкаталог с именем версии:

```text
releases/
  0.8.0/
    manifest.json
    manifest.json.signature
    nebula-agent-linux-amd64
    nebula-agent-linux-arm64
    nebula-agent-windows-amd64.exe
```

Скопируйте файлы из GitHub Release в каталог `releases/<version>/`, затем в NML UI откройте **Обновления → Найти релизы в каталоге** (или вызовите `POST /api/v1/updates/releases/scan` со step-up токеном). Backend проверит подпись, SHA-256 и размеры файлов перед регистрацией релиза. Каталог должен быть доступен контейнеру `nebula` (UID 1000) на чтение и запись, если используется загрузка из UI.

### Загрузка релиза из UI с GitHub

Страница **Обновления → Rollout агентов** умеет сама скачать подписанный релиз из GitHub:

1. В карточке «Подписанные релизы агента» выберите версию в списке **«Релиз на GitHub»**.
2. Нажмите **«Скачать с GitHub»** и подтвердите действие паролем/2FA.
3. Backend запрашивает релиз через GitHub API (`coralhl/nebula-meshlight`, переопределяется `NML_GITHUB_REPO`), скачивает `manifest.json`, `manifest.json.signature`, все бинарники из манифеста и при наличии Windows zip-пакет во временный каталог, проверяет подпись Ed25519 по встроенному публичному ключу, размеры и SHA-256 файлов.
4. Только после успешной проверки файлы атомарно переносятся в `releases/<version>/`, релиз регистрируется в БД и появляется в списке доступных для rollout и на странице «Установка». При ошибке скачивания или проверки временные файлы удаляются.

Для приватных форков можно задать `NML_GITHUB_TOKEN` (read-only доступ к Contents) в окружении backend; для публичного репозитория токен не нужен. Если каталог `/app/releases` смонтирован только для чтения, загрузка вернёт понятную ошибку `releases_dir_not_writable`.

API:

- `GET /api/v1/updates/github/releases` — список релизов GitHub с флагами `downloadable`, `downloaded`, `registered` (только администратор);
- `POST /api/v1/updates/github/releases/{tag}/download` — скачать и зарегистрировать выбранный релиз (требует step-up).

API управления релизами и rollout'ами:

- `GET /api/v1/updates/releases` — зарегистрированные подписанные релизы;
- `POST /api/v1/updates/releases` — регистрация манифеста вручную (`manifest`, `signature`), требует step-up;
- `POST /api/v1/updates/releases/scan` — сканирование каталога релизов, требует step-up;
- `GET /api/v1/updates/rollouts` — список rollout'ов с прогрессом;
- `POST /api/v1/updates/rollouts` — запуск: `release_id`, `network_id` (опционально), `group_id` (опционально), `canary_percent` (1..100), требует step-up;
- `POST /api/v1/updates/rollouts/{id}/pause`, `/resume`, `/rollback` — пауза, продолжение и откат на предыдущий релиз (создаёт новый rollout на 100% с предыдущей версией), требуют step-up.

В одной сети/инсталляции одновременно может быть только один активный или приостановленный rollout. В canary попадают только активные peer'ы с известными `os`/`arch` и подходящим артефактом; процент выбирается детерминированно по `hash(rollout_id:peer_id)`.

## Поведение агента

- Heartbeat (`POST /api/agent/v1/heartbeat`) возвращает `agent_update` только peer'ам, выбранным в активный rollout, если целевая версия отличается от текущей.
- Агент проверяет подпись манифеста встроенным публичным ключом, выбирает артефакт по `runtime.GOOS`/`runtime.GOARCH`, скачивает его, сверяет размер и SHA-256.
- Бинарник `<exe>.last-good` обновляется только после успешного heartbeat текущей версии: непроверенный кандидат не перезаписывает заведомо рабочую копию. Состояние хранится в `<data-dir>/selfupdate.json`. После установки кандидата агент перезапускает сам себя (Unix `exec`, Windows — перезапуск службы `NebulaMeshlightAgent`). Если кандидат `maxPendingAttempts` (3) раза запускается и не успевает выполнить успешный heartbeat, агент автоматически восстанавливает проверенный `last-good` и перезапускает себя. Сетевой сбой в одном долгом запуске сам по себе откат не вызывает: учитываются именно перезапуски без heartbeat. Автоматическое обновление выполняется только по rollout-у, ручное — командой `nebula-agent update` (также требует подписанный манифест).
- `nebula-agent rollback --data-dir ...` восстанавливает `<exe>.last-good` и перезапускает службу `nebula-agent`.
- Ошибка установки/обновления отправляется в следующий heartbeat как `degraded` с текстом ошибки; control plane автоматически ставит rollout на паузу (`auto-pause`) и сохраняет причину. После паузы peer'ы больше не получают задание на обновление.
- Rollout автоматически завершается (`completed`), когда все выбранные peer'ы сообщили целевую версию со статусом `ok`.

Если в `/api/agent/v1/updates` зарегистрированных релизов нет, backend сохраняет прежний сценарий с одним бинарником `/downloads/nebula-agent` для обратной совместимости со старыми агентами. Новый агент отказывается устанавливать обновление без подписанного манифеста.
