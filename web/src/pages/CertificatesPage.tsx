import { useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type { CA, Peer } from '../types'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, NoNetwork, formatDate, useAsync } from '../components/ui'
import { useI18n, type TFunction } from '../i18n'

function certStatus(peer: Peer, t: TFunction): {
  label: string
  code: 'ok' | 'revoked' | 'no_cert' | 'unknown' | 'expired' | 'expiring'
  tone: 'ok' | 'warn' | 'off'
  daysLeft: number | null
} {
  if (peer.status === 'revoked') return { label: 'revoked', code: 'revoked', tone: 'off', daysLeft: null }
  if (!peer.valid_until) return { label: t('нет сертификата'), code: 'no_cert', tone: 'off', daysLeft: null }
  const expiry = new Date(peer.valid_until).getTime()
  if (Number.isNaN(expiry)) return { label: t('неизвестно'), code: 'unknown', tone: 'off', daysLeft: null }
  const msLeft = expiry - Date.now()
  const daysLeft = Math.ceil(msLeft / 86_400_000)
  if (msLeft <= 0) return { label: t('истёк'), code: 'expired', tone: 'off', daysLeft }
  if (daysLeft <= 30) return { label: t('истекает'), code: 'expiring', tone: 'warn', daysLeft }
  return { label: 'ok', code: 'ok', tone: 'ok', daysLeft }
}

export default function CertificatesPage() {
  const { network } = useOutletContext<LayoutContext>()
  const { t } = useI18n()
  const { data, error, loading, reload } = useAsync(
    async () => {
      if (!network) return null
      const [peers, cas] = await Promise.all([
        api.listPeers(network.id),
        api.listCas(),
      ])
      return { peers: peers.items, cas: cas.items }
    },
    [network?.id],
  )
  const [notice, setNotice] = useState<string | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)
  const [filter, setFilter] = useState<'all' | 'attention'>('all')

  if (!network) return <NoNetwork />

  const caName = (cas: CA[]): string => {
    const ca = cas.find((c) => c.id === network.ca_id)
    return ca?.name ?? `#${network.ca_id}`
  }

  async function reissue(peer: Peer) {
    if (
      !window.confirm(
        t(
          'Перевыпустить сертификат для {name}? Агент получит новый сертификат при следующем опросе.',
          { name: peer.name },
        ),
      )
    ) {
      return
    }
    setActionError(null)
    setNotice(null)
    try {
      await api.reissuePeerCert(network!.id, peer.id)
      setNotice(t('Сертификат {name} перевыпущен', { name: peer.name }))
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  const peers = data?.peers ?? []
  const withStatus = peers.map((peer) => ({ peer, status: certStatus(peer, t) }))
  const attention = withStatus.filter(
    ({ peer, status }) =>
      peer.status !== 'revoked' && status.code !== 'ok',
  )
  const shown = filter === 'attention' ? attention : withStatus
  const counts = {
    total: peers.filter((p) => p.status !== 'revoked').length,
    ok: withStatus.filter(({ peer, status }) => peer.status !== 'revoked' && status.code === 'ok').length,
    warn: withStatus.filter(({ peer }) => peer.status !== 'revoked' && certStatus(peer, t).code === 'expiring').length,
    expired: withStatus.filter(
      ({ peer }) =>
        peer.status !== 'revoked' &&
        ['expired', 'no_cert'].includes(certStatus(peer, t).code),
    ).length,
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Сертификаты')}</h1>
          <p className="muted">{t("Сроки действия сертификатов peer'ов и перевыпуск")}</p>
        </div>
        <button className="btn" onClick={() => void reload()}>
          {t('Обновить')}
        </button>
      </div>
      <ErrorBox error={actionError || error} />
      {notice ? <div className="notice-box">{notice}</div> : null}

      <div className="stat-grid">
        <div className="stat-card">
          <div className="stat-value">{counts.total}</div>
          <div className="stat-label">{t('Сертификатов')}</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{counts.ok}</div>
          <div className="stat-label">{t('В порядке')}</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{counts.warn}</div>
          <div className="stat-label">{t('Истекают (≤30 дней)')}</div>
        </div>
        <div className="stat-card">
          <div className="stat-value">{counts.expired}</div>
          <div className="stat-label">{t('Истекли / нет')}</div>
        </div>
      </div>

      <div className="card">
        <div className="filters">
          <select
            value={filter}
            onChange={(e) => setFilter(e.target.value as 'all' | 'attention')}
          >
            <option value="all">{t('Все сертификаты')}</option>
            <option value="attention">
              {t('Требуют внимания ({count})', { count: attention.length })}
            </option>
          </select>
        </div>
        {loading && !data ? (
          <Loading />
        ) : shown.length === 0 ? (
          <p className="muted">{t('Нет сертификатов для отображения.')}</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Peer</th>
                  <th>IP</th>
                  <th>CA</th>
                  <th>Fingerprint</th>
                  <th>{t('Действует до')}</th>
                  <th>{t('Осталось')}</th>
                  <th>{t('Статус')}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {shown.map(({ peer, status }) => (
                  <tr key={peer.id} className={peer.status === 'revoked' ? 'row-muted' : ''}>
                    <td>{peer.name}</td>
                    <td className="mono">{peer.ip}</td>
                    <td>{caName(data?.cas ?? [])}</td>
                    <td className="mono small" title={peer.cert_fingerprint || ''}>
                      {peer.cert_fingerprint
                        ? `${peer.cert_fingerprint.slice(0, 16)}…`
                        : '—'}
                    </td>
                    <td>{formatDate(peer.valid_until)}</td>
                    <td>
                      {status.daysLeft === null
                        ? '—'
                        : status.daysLeft >= 0
                          ? t('{days} дн.', { days: status.daysLeft })
                          : t('{days} дн. назад', { days: Math.abs(status.daysLeft) })}
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          status.tone === 'ok'
                            ? 'badge-ok'
                            : status.tone === 'warn'
                              ? 'badge-warn'
                              : 'badge-off'
                        }`}
                      >
                        {status.label}
                      </span>
                    </td>
                    <td className="actions">
                      {peer.status !== 'revoked' ? (
                        <button className="btn btn-sm" onClick={() => void reissue(peer)}>
                          {t('Перевыпустить')}
                        </button>
                      ) : null}
                    </td>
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
