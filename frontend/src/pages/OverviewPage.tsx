import { useOutletContext } from 'react-router-dom'
import { useI18n } from '../i18n'
import { api } from '../api'
import { ErrorBox, Loading, NoNetwork, presenceLabel } from '../components/ui'
import type { LayoutContext } from '../layout'
import { useAsync } from '../components/ui'

export default function OverviewPage() {
  const { t } = useI18n()
  const { network } = useOutletContext<LayoutContext>()
  const { data: status, error, loading, reload } = useAsync(
    async () => (network ? api.networkStatus(network.id) : null),
    [network?.id],
  )

  if (!network) return <NoNetwork />

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{network.name}</h1>
          <p className="muted">
            {network.cidr} · DNS: {network.dns_domain || t('не задан')}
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
          <div className="stat-grid">
            <div className="stat-card">
              <div className="stat-value">{status.peers.online}</div>
              <div className="stat-label">Peers online</div>
              <div className="muted small">
                {t('всего {total}, offline {offline}', {
                  total: status.peers.total,
                  offline: status.peers.offline,
                })}
              </div>
              <div className="muted small">
                {(['active', 'idle', 'offline', 're-enroll'] as const)
                  .map((p) => `${presenceLabel(p, t)}: ${status.peers.by_presence[p] ?? 0}`)
                  .join(' · ')}
              </div>
              <div className="muted small">
                {t('ОС:')}{' '}
                {Object.entries(status.peers.by_os ?? {})
                  .map(([os, count]) => `${os}: ${count}`)
                  .join(' · ') || '—'}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-value">{status.lighthouses.length}</div>
              <div className="stat-label">Lighthouses</div>
              <div className="muted small">
                {status.lighthouses.filter((l) => l.online).length} online
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-value">{status.relays.length}</div>
              <div className="stat-label">Relays</div>
            </div>
            <div className="stat-card">
              <div className="stat-value">{status.state_version}</div>
              <div className="stat-label">State version</div>
            </div>
          </div>

          <div className="card">
            <h2>Lighthouses</h2>
            {status.lighthouses.length === 0 ? (
              <p className="muted">{t('Lighthouse не назначен.')}</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>Peer</th>
                    <th>Endpoint</th>
                    <th>{t('Статус')}</th>
                  </tr>
                </thead>
                <tbody>
                  {status.lighthouses.map((lh) => (
                    <tr key={lh.peer_id}>
                      <td>{lh.name}</td>
                      <td className="mono">{lh.endpoint}</td>
                      <td>
                        <span className={lh.online ? 'badge badge-ok' : 'badge badge-off'}>
                          {presenceLabel(lh.presence, t)}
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
            <p>
              {t('Домен:')} <strong>{status.dns.domain || t('не задан')}</strong>
            </p>
            <p>
              {t('Серверы:')} <span className="mono">{status.dns.servers.join(', ') || '—'}</span>
            </p>
          </div>
        </>
      ) : null}
    </div>
  )
}
