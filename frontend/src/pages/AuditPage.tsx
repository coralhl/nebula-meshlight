import { useEffect, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import { useI18n, type TFunction } from '../i18n'
import { api } from '../api'
import type { AuditEvent } from '../types'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, formatDate, useAsync } from '../components/ui'

function actionLabel(action: string, t: TFunction): string {
  const labels: Record<string, string> = {
    'ca.create': t('CA создан'),
    'ca.delete': t('CA удалён'),
    'network.create': t('Сеть создана'),
    'network.update': t('Сеть изменена'),
    'network.delete': t('Сеть удалена'),
    'group.create': t('Группа создана'),
    'group.update': t('Группа изменена'),
    'group.delete': t('Группа удалена'),
    'peer.update': t('Peer изменён'),
    'peer.disable': t('Peer отключён'),
    'peer.enable': t('Peer включён'),
    'peer.revoke': t('Peer отозван'),
    'peer.purge': t('Peer удалён навсегда'),
    'peer.reissue_cert': t('Сертификат перевыпущен'),
    'peer.rotate_token': t('Токен агента заменён'),
    'peer.enroll': t('Peer подключён'),
    'peer.cert_auto_renew': t('Сертификат продлён автоматически'),
    'peer.drift_detected': t('Обнаружен drift'),
    'setup_key.create': t('Setup key создан'),
    'setup_key.revoke': t('Setup key отозван'),
    'setup_key.purge': t('Setup key удалён'),
    'setup_key.delete': t('Setup key удалён'),
    'setup_key.purge_revoked': t('Удалены отозванные setup keys'),
    'policy.create': t('Политика создана'),
    'policy.update': t('Политика изменена'),
    'policy.delete': t('Политика удалена'),
    'route.create': t('Exit node создан'),
    'route.update': t('Exit node изменён'),
    'route.delete': t('Exit node удалён'),
    'resource.create': t('Ресурс создан'),
    'resource.update': t('Ресурс изменён'),
    'resource.delete': t('Ресурс удалён'),
    'resource_group.create': t('Группа ресурсов создана'),
    'resource_group.update': t('Группа ресурсов изменена'),
    'resource_group.delete': t('Группа ресурсов удалена'),
    'dns_record.create': t('DNS-запись создана'),
    'dns_record.update': t('DNS-запись изменена'),
    'dns_record.delete': t('DNS-запись удалена'),
    'settings.update': t('Настройки изменены'),
    'auth.login': t('Вход в систему'),
    'auth.step_up': t('Подтверждение действия'),
    'auth.2fa_enabled': t('2FA включена'),
    'auth.2fa_disabled': t('2FA отключена'),
    'setup.create_admin': t('Создан администратор'),
    'api_token.create': t('API-токен создан'),
    'api_token.revoke': t('API-токен отозван'),
    'api_token.delete': t('API-токен удалён'),
    'backup.export': t('Бэкап экспортирован'),
    'backup.import': t('Бэкап импортирован'),
    'invitation.create': t('Приглашение создано'),
    'invitation.accept': t('Приглашение принято'),
    'invitation.revoke': t('Приглашение отозвано'),
    'user.update': t('Пользователь изменён'),
    'user.delete': t('Пользователь удалён'),
    'agent_release.register': t('Релиз агента зарегистрирован'),
    'agent_release.scan': t('Сканирование релизов'),
    'agent_release.download': t('Релиз скачан с GitHub'),
    'agent_release.delete': t('Релиз агента удалён'),
    'agent_rollout.start': t('Rollout запущен'),
    'agent_rollout.pause': t('Rollout приостановлен'),
    'agent_rollout.resume': t('Rollout возобновлён'),
    'agent_rollout.rollback': t('Откат rollout'),
    'agent_rollout.auto_paused': t('Rollout приостановлен автоматически'),
    'agent_rollout.completed': t('Rollout завершён'),
  }
  return labels[action] ?? action
}

function objectTypeLabel(type: string, t: TFunction): string {
  const labels: Record<string, string> = {
    ca: t('CA'),
    network: t('Сеть'),
    group: t('Группа'),
    peer: 'Peer',
    setup_key: 'Setup key',
    policy: t('Политика'),
    resource: t('Ресурс'),
    resource_group: t('Группа ресурсов'),
    route: 'Exit node',
    dns_record: t('DNS-запись'),
    settings: t('Настройки'),
    user: t('Пользователь'),
    invitation: t('Приглашение'),
    api_token: t('API-токен'),
    agent_release: t('Релиз агента'),
    agent_rollout: 'Rollout',
    backup: t('Бэкап'),
  }
  return labels[type] ?? type
}

function objectName(event: AuditEvent): string | null {
  const details = event.details ?? {}
  const name = details.username ?? details.name ?? details.release_version
  return typeof name === 'string' && name.trim() ? name : null
}

function fieldName(value: string, t: TFunction): string {
  const labels: Record<string, string> = {
    name: t('Имя'),
    dns_name: 'DNS',
    group_ids: t('Группы'),
    is_lighthouse: 'Lighthouse',
    is_relay: 'Relay',
    lighthouse_endpoint: 'Lighthouse endpoint',
    enabled: t('Включена'),
    description: t('Описание'),
    target: t('Назначение'),
    ports: t('Порты'),
    proto: t('Протокол'),
  }
  return labels[value] ?? value
}

function formatDetailValue(key: string, value: unknown, t: TFunction): string {
  if (key === 'fields' && Array.isArray(value)) {
    return value.map((item) => fieldName(String(item), t)).join(', ')
  }
  if (Array.isArray(value)) return value.map((item) => String(item)).join(', ')
  if (value && typeof value === 'object') return JSON.stringify(value)
  if (typeof value === 'boolean') return value ? t('да') : t('нет')
  return String(value)
}

function detailsText(details: Record<string, unknown> | null, t: TFunction): string {
  if (!details) return '—'
  const labels: Record<string, string> = {
    name: t('Имя'),
    username: t('Логин'),
    ip: 'IP',
    hostname: 'Hostname',
    fields: t('Поля'),
    files: t('Файлы'),
    deleted: t('Удалено'),
    releases: t('Релизов'),
    errors: t('Ошибок'),
    format_version: t('Формат'),
    imported: t('Импортировано'),
    release_version: t('Версия релиза'),
    network_id: t('Сеть'),
    group_id: t('Группа'),
    canary_percent: t('Canary, %'),
    targets: t('Цели'),
    peer: 'Peer',
    error: t('Ошибка'),
    from_version: t('С версии'),
    to_version: t('На версию'),
    new_rollout_id: t('Новый rollout'),
    expires_at: t('Действует до'),
    role: t('Роль'),
    source: t('Источник'),
    default_group_id: t('Группа по умолчанию'),
    reusable: t('Многоразовый'),
    max_uses: t('Максимум использований'),
  }
  const parts: string[] = []
  for (const [key, value] of Object.entries(details)) {
    if (value === null || value === undefined || value === '') continue
    if (key === 'to_version' && details.from_version === undefined) continue
    parts.push(`${labels[key] ?? key}: ${formatDetailValue(key, value, t)}`)
  }
  return parts.length > 0 ? parts.join('; ') : '—'
}

function formatAuditDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(date.getDate())}.${pad(date.getMonth() + 1)}.${String(date.getFullYear()).slice(-2)} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export default function AuditPage() {
  const { t } = useI18n()
  const { networks } = useOutletContext<LayoutContext>()
  const [networkFilter, setNetworkFilter] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [usernameFilter, setUsernameFilter] = useState('')
  const [actionFilter, setActionFilter] = useState('')
  const [objectTypeFilter, setObjectTypeFilter] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [changesOnly, setChangesOnly] = useState(false)
  const pageSize = 100
  const [offset, setOffset] = useState(0)

  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(searchInput.trim()), 350)
    return () => window.clearTimeout(timer)
  }, [searchInput])

  const {
    data: filterOptions,
    reload: reloadFilterOptions,
  } = useAsync(() => api.getAuditFilters(), [])

  const invalidRange = Boolean(dateFrom && dateTo && dateFrom > dateTo)
  const { data, error, loading, reload } = useAsync(
    () =>
      invalidRange
        ? Promise.resolve(null)
        : api.listAuditEvents({
        networkId: networkFilter ? Number(networkFilter) : null,
        q: search || undefined,
        username: usernameFilter || undefined,
        action: actionFilter || undefined,
        objectType: objectTypeFilter || undefined,
        dateFrom: dateFrom ? new Date(`${dateFrom}T00:00:00`).toISOString() : undefined,
        dateTo: dateTo ? new Date(`${dateTo}T23:59:59.999`).toISOString() : undefined,
        changesOnly: changesOnly || undefined,
        limit: pageSize,
        offset,
      }),
    [
      networkFilter,
      search,
      usernameFilter,
      actionFilter,
      objectTypeFilter,
      dateFrom,
      dateTo,
      changesOnly,
      invalidRange,
      offset,
    ],
  )

  useEffect(() => {
    setOffset(0)
  }, [
    networkFilter,
    search,
    usernameFilter,
    actionFilter,
    objectTypeFilter,
    dateFrom,
    dateTo,
    changesOnly,
  ])

  const events: AuditEvent[] = data?.items ?? []
  const hasPrev = offset > 0
  const hasNext = data ? offset + pageSize < data.total : false
  const hasFilters = Boolean(
    networkFilter ||
      searchInput ||
      usernameFilter ||
      actionFilter ||
      objectTypeFilter ||
      dateFrom ||
      dateTo ||
      changesOnly,
  )

  function resetFilters() {
    setNetworkFilter('')
    setSearchInput('')
    setSearch('')
    setUsernameFilter('')
    setActionFilter('')
    setObjectTypeFilter('')
    setDateFrom('')
    setDateTo('')
    setChangesOnly(false)
    setOffset(0)
  }

  const actionChoices = Array.from(
    new Set([...(filterOptions?.actions ?? []), ...(actionFilter ? [actionFilter] : [])]),
  ).sort()
  const objectTypeChoices = Array.from(
    new Set([...(filterOptions?.object_types ?? []), ...(objectTypeFilter ? [objectTypeFilter] : [])]),
  ).sort()
  const usernameChoices = filterOptions?.usernames ?? []

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Журнал операций')}</h1>
          <p className="muted">{t('Кто и что менял в control plane')}</p>
        </div>
        <button
          className="btn"
          onClick={() => {
            void reload()
            void reloadFilterOptions()
          }}
        >
          {t('Обновить')}
        </button>
      </div>
      {invalidRange ? null : <ErrorBox error={error} />}

      <div className="card">
        <div className="filters">
          <select
            aria-label={t('Все сети')}
            value={networkFilter}
            onChange={(e) => setNetworkFilter(e.target.value)}
          >
            <option value="">{t('Все сети')}</option>
            {networks.map((network) => (
              <option key={network.id} value={network.id}>
                {network.name}
              </option>
            ))}
          </select>
          <input
            aria-label={t('Поиск по всему журналу')}
            placeholder={t('Поиск по действию, пользователю, объекту, деталям')}
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
          />
          <select
            aria-label={t('Все пользователи')}
            value={usernameFilter}
            onChange={(e) => setUsernameFilter(e.target.value)}
          >
            <option value="">{t('Все пользователи')}</option>
            {usernameChoices.map((username) => (
              <option key={username} value={username}>
                {username}
              </option>
            ))}
          </select>
          <select
            aria-label={t('Все действия')}
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
          >
            <option value="">{t('Все действия')}</option>
            {actionChoices.map((action) => (
              <option key={action} value={action} title={action}>
                {actionLabel(action, t)}
              </option>
            ))}
          </select>
          <select
            aria-label={t('Все типы объектов')}
            value={objectTypeFilter}
            onChange={(e) => setObjectTypeFilter(e.target.value)}
          >
            <option value="">{t('Все типы объектов')}</option>
            {objectTypeChoices.map((type) => (
              <option key={type} value={type}>
                {objectTypeLabel(type, t)}
              </option>
            ))}
          </select>
        </div>
        <div className="filters audit-date-filters">
          <label className="audit-date-label">
            <span className="muted small">{t('С даты')}</span>
            <input
              type="date"
              aria-label={t('С даты')}
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
            />
          </label>
          <label className="audit-date-label">
            <span className="muted small">{t('По дату')}</span>
            <input
              type="date"
              aria-label={t('По дату')}
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
            />
          </label>
          <label className="checkbox-label filters-checkbox">
            <input
              type="checkbox"
              checked={changesOnly}
              onChange={(e) => setChangesOnly(e.target.checked)}
            />
            {t('Только изменения')}
          </label>
          {hasFilters ? (
            <button type="button" className="link-btn" onClick={resetFilters}>
              {t('Сбросить фильтры')}
            </button>
          ) : null}
        </div>
        {dateFrom && dateTo && dateFrom > dateTo ? (
          <p className="error-inline small">{t('Дата начала периода позже даты окончания.')}</p>
        ) : null}
        {loading && !data ? (
          <Loading />
        ) : events.length === 0 ? (
          <p className="muted">
            {hasFilters ? t('Нет событий по выбранным фильтрам.') : t('Событий пока нет.')}
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t('Время')}</th>
                  <th>{t('Пользователь')}</th>
                  <th>{t('Действие')}</th>
                  <th>{t('Объект')}</th>
                  <th>{t('Сеть')}</th>
                  <th>{t('Детали')}</th>
                </tr>
              </thead>
              <tbody>
                {events.map((event) => {
                  const name =
                    objectName(event) ??
                    (event.object_type === 'user' ? event.username : null)
                  const actor = event.username || t('система')
                  const detail = detailsText(event.details, t)
                  return (
                    <tr key={event.id}>
                      <td className="small nowrap" title={formatDate(event.created_at)}>
                        {formatAuditDate(event.created_at)}
                      </td>
                      <td className="nowrap">{actor}</td>
                      <td title={event.action}>
                        {actionLabel(event.action, t)}
                        {event.details?.source === 'mcp' ? (
                          <> <span className="badge">MCP</span></>
                        ) : null}
                      </td>
                      <td className="small">
                        {objectTypeLabel(event.object_type, t)}
                        {name ? ` · ${name}` : event.object_id !== null ? ` #${event.object_id}` : ''}
                      </td>
                      <td>
                        {event.network_id
                          ? networks.find((network) => network.id === event.network_id)?.name ??
                            `#${event.network_id}`
                          : '—'}
                      </td>
                      <td className="small" title={detail}>
                        {detail}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        {data && data.total > 0 && !(dateFrom && dateTo && dateFrom > dateTo) ? (
          <div className="form-actions audit-pager" style={{ marginTop: 12 }}>
            <span className="muted small">
              {t('Показано {from}–{to} из {total}', {
                from: offset + 1,
                to: Math.min(offset + pageSize, data.total),
                total: data.total,
              })}
            </span>
            <div className="form-actions" style={{ margin: 0 }}>
              <button
                className="btn"
                type="button"
                disabled={!hasPrev || loading}
                onClick={() => setOffset((value) => Math.max(0, value - pageSize))}
              >
                {t('Назад')}
              </button>
              <button
                className="btn"
                type="button"
                disabled={!hasNext || loading}
                onClick={() => setOffset((value) => value + pageSize)}
              >
                {t('Вперёд')}
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  )
}
