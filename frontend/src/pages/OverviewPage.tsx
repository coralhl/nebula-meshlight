import { Link } from 'react-router-dom'
import { useI18n } from '../i18n'
import { api } from '../api'
import { ErrorBox, Loading, NoNetwork, presenceLabel, useAsync } from '../components/ui'
import type { LayoutContext } from '../layout'
import type { PeerIssue } from '../peerAttention'
import { CERT_WARNING_DAYS, PEER_ISSUES, peerIssues } from '../peerAttention'
import { useOutletContext } from 'react-router-dom'

function issueLabel(issue: PeerIssue, t: (key: string) => string): string {
  switch (issue) {
    case 'offline':
      return t('Офлайн')
    case 'error':
      return t('Ошибки агента')
    case 'drift':
      return t('Дрейф конфигурации')
    case 'cert_expiring':
      return t('Сертификат истекает')
  }
}

export default function OverviewPage() {
  const { t } = useI18n()
  const { network } = useOutletContext<LayoutContext>()
  const { data, error, loading, reload } = useAsync(
    async () => {
      if (!network) return null
      const [status, peerPage] = await Promise.all([
        api.networkStatus(network.id),
        api.listPeers(network.id),
      ])
      return { status, peers: peerPage.items }
    },
    [network?.id],
  )
  const status = data?.status ?? null

  if (!network) return <NoNetwork />

  const onlineLighthouses = status?.lighthouses.filter((lighthouse) => lighthouse.online).length ?? 0
  const onlineRelays = status?.relays.filter((relay) => relay.online).length ?? 0
  const presenceOrder = ['active', 'idle', 'offline', 're-enroll'] as const
  const osEntries = Object.entries(status?.peers.by_os ?? {})
  const peers = data?.peers ?? []
  const issueCounts: Record<PeerIssue, number> = {
    offline: 0,
    error: 0,
    drift: 0,
    cert_expiring: 0,
  }
  const attentionPeers = peers
    .map((peer) => ({ peer, issues: peerIssues(peer) }))
    .filter((entry) => entry.issues.length > 0)
    .sort((a, b) => a.peer.name.localeCompare(b.peer.name))
  for (const entry of attentionPeers) {
    for (const issue of entry.issues) issueCounts[issue] += 1
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{network.name}</h1>
          <p className="muted">
            {network.cidr}, DNS: {network.dns_domain || t('не задан')}
            {status ? (
              <span
                className="overview-state-version"
                title={t('Версия состояния')}
              >
                {', '}v{status.state_version}
              </span>
            ) : null}
          </p>
        </div>
        <button className="btn" onClick={() => void reload()}>
          {t('Обновить')}
        </button>
      </div>
      <ErrorBox error={error} />
      {loading && !data ? (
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

          <section className="card attention-panel" aria-label={t('Требует внимания')}>
            <div className="modal-toolbar" style={{ marginBottom: 10 }}>
              <h2 style={{ margin: 0 }}>{t('Требует внимания')}</h2>
              {attentionPeers.length > 0 ? (
                <Link className="btn btn-sm" to="/peers?attention=1">
                  {t('Все проблемные ({count})', { count: attentionPeers.length })}
                </Link>
              ) : null}
            </div>
            {attentionPeers.length === 0 ? (
              <p className="muted small attention-ok" style={{ margin: 0 }}>
                <span className="fleet-dot presence-active" />
                {t('Проблем с доступностью, конфигурацией и сертификатами не обнаружено.')}
              </p>
            ) : (
              <>
                <div className="attention-categories">
                  {PEER_ISSUES.map((issue) => (
                    <Link
                      key={issue}
                      to={`/peers?issue=${issue}`}
                      className={`attention-cat${issueCounts[issue] === 0 ? ' attention-cat-zero' : ''}`}
                    >
                      <strong>{issueCounts[issue]}</strong>
                      <span>{issueLabel(issue, t)}</span>
                    </Link>
                  ))}
                </div>
                <p className="muted small" style={{ margin: '8px 0 0' }}>
                  {t('Сертификаты: предупреждение за {days} дней до истечения.', { days: CERT_WARNING_DAYS })}
                </p>
                <ul className="attention-list">
                  {attentionPeers.slice(0, 8).map(({ peer, issues }) => (
                    <li key={peer.id}>
                      <Link to={`/peers?open=${peer.id}`} className="attention-peer-link">
                        <span className="attention-peer-name">
                          <strong>{peer.name}</strong>{' '}
                          <span className="mono muted small">{peer.ip}</span>
                        </span>
                        <span className="attention-peer-badges">
                          {issues.map((issue) => (
                            <span
                              key={issue}
                              className={`badge ${
                                issue === 'offline'
                                  ? 'badge-off'
                                  : issue === 'error' || issue === 'drift'
                                    ? 'badge-warn'
                                    : ''
                              }`}
                            >
                              {issueLabel(issue, t)}
                            </span>
                          ))}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>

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
                  <div className="table-wrap">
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
                  </div>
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
