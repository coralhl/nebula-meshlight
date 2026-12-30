import { useState } from 'react'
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
    'peer.reissue_cert': t('Сертификат перевыпущен'),
    'peer.rotate_token': t('Токен агента заменён'),
    'peer.enroll': t('Peer подключён'),
    'setup_key.create': t('Setup key создан'),
    'setup_key.revoke': t('Setup key отозван'),
    'setup_key.purge': t('Setup key удалён'),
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
    'setup.create_admin': t('Создан администратор'),
  }
  return labels[action] ?? action
}

function detailsText(details: Record<string, unknown> | null): string {
  if (!details) return '—'
  return Object.entries(details)
    .map(([key, value]) => `${key}: ${typeof value === 'string' ? value : JSON.stringify(value)}`)
    .join(' · ')
}

export default function AuditPage() {
  const { t } = useI18n()
  const { networks } = useOutletContext<LayoutContext>()
  const [networkFilter, setNetworkFilter] = useState('')
  const [search, setSearch] = useState('')
  const { data, error, loading, reload } = useAsync(
    () =>
      api.listAuditEvents({
        networkId: networkFilter ? Number(networkFilter) : null,
        limit: 200,
      }),
    [networkFilter],
  )

  const events: AuditEvent[] = (data?.items ?? []).filter((event) => {
    if (!search) return true
    const q = search.toLowerCase()
    return (
      event.action.toLowerCase().includes(q) ||
      (event.username ?? '').toLowerCase().includes(q) ||
      event.object_type.toLowerCase().includes(q) ||
      actionLabel(event.action, t).toLowerCase().includes(q)
    )
  })

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Журнал операций')}</h1>
          <p className="muted">{t('Кто и что менял в control plane')}</p>
        </div>
        <button className="btn" onClick={() => void reload()}>
          {t('Обновить')}
        </button>
      </div>
      <ErrorBox error={error} />

      <div className="card">
        <div className="filters">
          <select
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
            placeholder={t('Поиск по действию, пользователю, объекту')}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        {loading && !data ? (
          <Loading />
        ) : events.length === 0 ? (
          <p className="muted">{t('Событий пока нет.')}</p>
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
                {events.map((event) => (
                  <tr key={event.id}>
                    <td className="small">{formatDate(event.created_at)}</td>
                    <td>{event.username || 'system'}</td>
                    <td>
                      <span title={event.action}>{actionLabel(event.action, t)}</span>
                    </td>
                    <td className="small">
                      {event.object_type}
                      {event.object_id !== null ? ` #${event.object_id}` : ''}
                    </td>
                    <td>
                      {event.network_id
                        ? networks.find((n) => n.id === event.network_id)?.name ??
                          `#${event.network_id}`
                        : '—'}
                    </td>
                    <td className="small">{detailsText(event.details)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
