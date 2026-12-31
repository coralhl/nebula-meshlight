import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type { CA, Network, Peer } from '../types'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, Modal, formatDate, useAsync } from '../components/ui'
import { StepUpCancelled, useStepUp } from '../stepup'
import { useI18n } from '../i18n'

export default function NetworksPage() {
  const { networks, selectNetwork, reloadNetworks } = useOutletContext<LayoutContext>()
  const { t } = useI18n()
  const navigate = useNavigate()
  const { requestStepUp } = useStepUp()
  const { data: casPage, error: casError } = useAsync(() => api.listCas(), [])
  const cas: CA[] = casPage?.items ?? []
  const [error, setError] = useState<unknown>(null)
  const [editing, setEditing] = useState<Network | null>(null)
  const [peersNetwork, setPeersNetwork] = useState<Network | null>(null)

  const networkIdsKey = networks.map((n) => n.id).join(',')
  const {
    data: peersByNetwork,
    error: peersError,
    reload: reloadPeers,
  } = useAsync<Record<number, Peer[]>>(
    async () => {
      const result: Record<number, Peer[]> = {}
      await Promise.all(
        networks.map(async (network) => {
          const page = await api.listPeers(network.id)
          result[network.id] = page.items.filter((peer) => peer.status !== 'revoked')
        }),
      )
      return result
    },
    [networkIdsKey],
  )

  const [name, setName] = useState('')
  const [cidr, setCidr] = useState('')
  const [caId, setCaId] = useState<number | ''>('')
  const [dnsDomain, setDnsDomain] = useState('')

  async function onCreate(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      const created = await api.createNetwork({
        name,
        cidr,
        ca_id: Number(caId),
        dns_domain: dnsDomain.trim() || null,
      })
      await reloadNetworks()
      selectNetwork(created.id)
      setName('')
      setCidr('')
      setCaId('')
      setDnsDomain('')
    } catch (err) {
      setError(err)
    }
  }

  async function onDelete(network: Network) {
    if (!window.confirm(t('Удалить сеть «{name}»?', { name: network.name }))) return
    setError(null)
    try {
      const stepUpToken = await requestStepUp()
      await api.deleteNetwork(network.id, stepUpToken)
      await reloadNetworks()
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setError(err)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Сети')}</h1>
          <p className="muted">{t('Оверлейные сети Nebula')}</p>
        </div>
      </div>
      <ErrorBox error={error || casError || peersError} />

      <details className="card create-details">
        <summary>{t('Создать сеть')}</summary>
        
        {cas.length === 0 ? (
          <p className="muted">
            {t('Сначала создайте CA в разделе')} <Link to="/cas">CA</Link>.
          </p>
        ) : (
          <form className="form-grid" onSubmit={onCreate}>
            <label>
              {t('Имя')}
              <input value={name} onChange={(e) => setName(e.target.value)} required />
            </label>
            <label>
              {t('CIDR оверлея')}
              <input
                value={cidr}
                onChange={(e) => setCidr(e.target.value)}
                placeholder="10.100.0.0/16"
                required
              />
            </label>
            <label>
              CA
              <select value={caId} onChange={(e) => setCaId(Number(e.target.value))} required>
                <option value="">{t('— выберите CA —')}</option>
                {cas.map((ca) => (
                  <option key={ca.id} value={ca.id}>
                    {ca.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t('DNS-домен (опционально)')}
              <input
                value={dnsDomain}
                onChange={(e) => setDnsDomain(e.target.value)}
                placeholder="office.nebula"
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit">
                {t('Создать сеть')}
              </button>
            </div>
          </form>
        )}
      </details>

      <div className="card">
        <h2>{t('Все сети')}</h2>
        <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>{t('Имя')}</th>
              <th>CIDR</th>
              <th>DNS</th>
              <th>CA</th>
              <th>{t("Peer'ы")}</th>
              <th>{t('Версия')}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {networks.map((network) => (
              <tr key={network.id}>
                <td>
                  <button className="link-btn" onClick={() => selectNetwork(network.id)}>
                    {network.name}
                  </button>
                </td>
                <td className="mono">{network.cidr}</td>
                <td>{network.dns_domain || '—'}</td>
                <td>{cas.find((c) => c.id === network.ca_id)?.name ?? `#${network.ca_id}`}</td>
                <td>
                  {peersByNetwork?.[network.id]?.length ?? '…'}{' '}
                  <button
                    className="btn btn-sm"
                    onClick={() => setPeersNetwork(network)}
                  >
                    {t('Состав')}
                  </button>
                </td>
                <td>{network.state_version}</td>
                <td className="actions">
                  <button className="btn btn-sm" onClick={() => setEditing(network)}>
                    {t('Изменить')}
                  </button>
                  <button className="btn btn-sm btn-danger" onClick={() => void onDelete(network)}>
                    {t('Удалить')}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </div>

      {editing ? (
        <EditNetworkModal
          network={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            void reloadNetworks()
          }}
        />
      ) : null}

      {peersNetwork ? (
        <NetworkPeersModal
          network={peersNetwork}
          peers={peersByNetwork?.[peersNetwork.id] ?? []}
          onClose={() => setPeersNetwork(null)}
          onRevoked={() => {
            void reloadPeers()
            void reloadNetworks()
          }}
          onOpenPeers={() => {
            selectNetwork(peersNetwork.id)
            setPeersNetwork(null)
            navigate('/peers')
          }}
          onConnect={() => {
            selectNetwork(peersNetwork.id)
            setPeersNetwork(null)
            navigate('/setup-keys')
          }}
        />
      ) : null}
    </div>
  )
}

function NetworkPeersModal({
  network,
  peers,
  onClose,
  onRevoked,
  onOpenPeers,
  onConnect,
}: {
  network: Network
  peers: Peer[]
  onClose: () => void
  onRevoked: () => void
  onOpenPeers: () => void
  onConnect: () => void
}) {
  const { t } = useI18n()
  const { requestStepUp } = useStepUp()
  const [error, setError] = useState<unknown>(null)
  const [busyId, setBusyId] = useState<number | null>(null)

  async function revoke(peer: Peer) {
    if (
      !window.confirm(
        t('Отозвать peer {name} из сети {network}?', {
          name: peer.name,
          network: network.name,
        }),
      )
    )
      return
    setError(null)
    setBusyId(peer.id)
    try {
      const stepUpToken = await requestStepUp()
      await api.revokePeer(network.id, peer.id, stepUpToken)
      onRevoked()
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setError(err)
    } finally {
      setBusyId(null)
    }
  }

  return (
    <Modal title={t('Peers в сети {name}', { name: network.name })} onClose={onClose} wide>
      <ErrorBox error={error} />
      <div className="modal-toolbar">
        <span className="muted">
          {network.cidr} · {t('{count} peer(ов)', { count: peers.length })}
        </span>
        <div className="head-actions">
          <button className="btn btn-sm" onClick={onOpenPeers}>
            {t('Открыть Peers')}
          </button>
          <button className="btn btn-sm btn-primary" onClick={onConnect}>
            {t('Подключить peer')}
          </button>
        </div>
      </div>
      {peers.length === 0 ? (
        <p className="muted">{t("В этой сети пока нет peer'ов.")}</p>
      ) : (
        <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>{t('Имя')}</th>
              <th>IP</th>
              <th>DNS</th>
              <th>{t('Статус')}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {peers.map((peer) => (
              <tr key={peer.id}>
                <td>{peer.name}</td>
                <td className="mono">{peer.ip}</td>
                <td className="mono">{peer.dns_name}</td>
                <td>
                  <span className={`badge badge-${peer.status === 'active' ? 'ok' : 'off'}`}>
                    {peer.status}
                  </span>
                </td>
                <td className="actions">
                  <button
                    className="btn btn-sm btn-danger"
                    disabled={busyId === peer.id}
                    onClick={() => void revoke(peer)}
                  >
                    {t('Отозвать')}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
      <p className="muted small" style={{ marginTop: 14 }}>
        {t(
          "Peer привязывается к одной сети при enroll. Переместить существующего peer'а в другую сеть нельзя: для другой сети нужны новый IP, сертификат и отдельный enroll. Для удаления из сети выполните отзыв, для добавления — создайте setup key и подключите новый peer.",
        )}
      </p>
      <div className="form-actions">
        <button className="btn" onClick={onClose}>
          {t('Закрыть')}
        </button>
      </div>
    </Modal>
  )
}

function EditNetworkModal({
  network,
  onClose,
  onSaved,
}: {
  network: Network
  onClose: () => void
  onSaved: () => void
}) {
  const { t } = useI18n()
  const [name, setName] = useState(network.name)
  const [dnsDomain, setDnsDomain] = useState(network.dns_domain ?? '')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  async function save(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api.updateNetwork(network.id, {
        name,
        dns_domain: dnsDomain.trim() || null,
      })
      onSaved()
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title={t('Сеть {name}', { name: network.name })} onClose={onClose}>
      <form className="form-stack" onSubmit={save}>
        <ErrorBox error={error} />
        <p className="muted">
          {t('Создана: {date}', { date: formatDate(network.created_at) })}
        </p>
        <label>
          {t('Имя')}
          <input value={name} onChange={(e) => setName(e.target.value)} required />
        </label>
        <label>
          {t('DNS-домен')}
          <input
            value={dnsDomain}
            onChange={(e) => setDnsDomain(e.target.value)}
            placeholder="office.nebula"
          />
        </label>
        <div className="form-actions">
          <button className="btn" type="button" onClick={onClose}>
            {t('Отмена')}
          </button>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {t('Сохранить')}
          </button>
        </div>
      </form>
    </Modal>
  )
}
