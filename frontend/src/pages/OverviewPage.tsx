import { useOutletContext } from 'react-router-dom'
import { useI18n } from '../i18n'
import { api } from '../api'
import { ErrorBox, Loading, NoNetwork, presenceLabel, useAsync } from '../components/ui'
import type { LayoutContext } from '../layout'

export default function OverviewPage() {
  const { t } = useI18n()
  const { network } = useOutletContext<LayoutContext>()
  const { data: status, error, loading, reload } = useAsync(
    async () => (network ? api.networkStatus(network.id) : null),
    [network?.id],
  )

  if (!network) return <NoNetwork />

  const onlineLighthouses = status?.lighthouses.filter((lighthouse) => lighthouse.online).length ?? 0
  const onlineRelays = status?.relays.filter((relay) => relay.online).length ?? 0
  const presenceOrder = ['active', 'idle', 'offline', 're-enroll'] as const
  const osEntries = Object.entries(status?.peers.by_os ?? {})

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{network.name}</h1>
          <p className="muted">
            {network.cidr} · DNS: {network.dns_domain || t('не задан')}
            {status ? (
              <span
                className="overview-state-version"
                title={t('Версия состояния')}
              >
                {' '}· v{status.state_version}
              </span>
            ) : null}
          </p>
        </div>
        <button className="btn" onClick={() => void reload()}>
          {t('Обновить')}
        </button>
      </div>
      <ErrorBox error={error} />
      {loading && !status ? (
        <Loading />
      ) : status ? (
        <>
          <div className="overview-pulse" aria-label={t('Состояние сети')}>
            <div className="pulse-cell">
              <span className="pulse-label">{t('Peer-хосты онлайн')}</span>
              <span className="pulse-value">{status.peers.online}</span>
              <span className="pulse-detail">
                {t('всего {total}, офлайн {offline}', {
                  total: status.peers.total,
                  offline: status.peers.offline,
                })}
              </span>
            </div>
            <div className="pulse-cell">
              <span className="pulse-label">{t('Lighthouse-узлы')}</span>
              <span className="pulse-value">{status.lighthouses.length}</span>
              <span className="pulse-detail">
                {status.lighthouses.length > 0
                  ? t('{online} из {total} онлайн', {
                      online: onlineLighthouses,
                      total: status.lighthouses.length,
                    })
                  : t('Lighthouse не назначен.')}
              </span>
            </div>
            <div className="pulse-cell">
              <span className="pulse-label">{t('Relay-узлы')}</span>
              <span className="pulse-value">{status.relays.length}</span>
              <span className="pulse-detail">
                {status.relays.length > 0
                  ? t('{online} из {total} онлайн', {
                      online: onlineRelays,
                      total: status.relays.length,
                    })
                  : t('Relay не назначен.')}
              </span>
            </div>
          </div>

          <div className="overview-layout">
            <div className="card">
              <h2>{t('Состав парка')}</h2>
              <div className="fleet-grid">
                <div>
                  <h3>{t('Доступность')}</h3>
                  <div className="fleet-list">
                    {presenceOrder.map((presence) => (
                      <div className="fleet-row" key={presence}>
                        <span className="fleet-row-label">
                          <span className={`fleet-dot presence-${presence}`} />
                          {presenceLabel(presence, t)}
                        </span>
                        <strong>{status.peers.by_presence[presence] ?? 0}</strong>
                      </div>
                    ))}
                  </div>
                </div>
                <div>
                  <h3>{t('Операционные системы')}</h3>
                  <div className="fleet-list">
                    {osEntries.length > 0 ? (
                      osEntries.map(([os, count]) => (
                        <div className="fleet-row" key={os}>
                          <span className="fleet-row-label">{os}</span>
                          <strong>{count}</strong>
                        </div>
                      ))
                    ) : (
                      <p className="muted small">{t('нет данных')}</p>
                    )}
                  </div>
                </div>
              </div>
            </div>

            <div className="overview-side">
              <div className="card">
                <h2>{t('Lighthouse-узлы')}</h2>
                {status.lighthouses.length === 0 ? (
                  <p className="muted">{t('Lighthouse не назначен.')}</p>
                ) : (
                  <table>
                    <thead>
                      <tr>
                        <th>Peer</th>
                        <th>{t('Адрес')}</th>
                        <th>{t('Статус')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {status.lighthouses.map((lighthouse) => (
                        <tr key={lighthouse.peer_id}>
                          <td>{lighthouse.name}</td>
                          <td className="mono small">{lighthouse.endpoint}</td>
                          <td>
                            <span className={lighthouse.online ? 'badge badge-ok' : 'badge badge-off'}>
                              {presenceLabel(lighthouse.presence, t)}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>

              <div className="card">
                <h2>DNS</h2>
                <dl className="kv-grid overview-dns">
                  <dt>{t('Домен')}</dt>
                  <dd>
                    <strong>{status.dns.domain || t('не задан')}</strong>
                  </dd>
                  <dt>{t('Серверы')}</dt>
                  <dd className="mono small">{status.dns.servers.join(', ') || '—'}</dd>
                </dl>
              </div>
            </div>
          </div>
        </>
      ) : null}
    </div>
  )
}
