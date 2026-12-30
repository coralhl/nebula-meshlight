import { useEffect, useState, type FormEvent, type MouseEvent } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type {
  Group,
  Peer,
  PeerConfig,
  Policy,
  Resource,
  ResourceGroup,
  Route,
} from '../types'
import type { LayoutContext } from '../layout'
import {
  ErrorBox,
  Loading,
  Modal,
  NoNetwork,
  formatDate,
  presenceBadgeClass,
  presenceLabel,
  useAsync,
} from '../components/ui'
import { PeerCardContent } from '../components/PeerCard'
import { useI18n } from '../i18n'
import { StepUpCancelled, useStepUp } from '../stepup'

function formatShortDate(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(date.getDate())}.${pad(date.getMonth() + 1)}.${String(date.getFullYear()).slice(-2)} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function peerStatusLabel(peer: Peer, t: (key: string) => string): string {
  if (peer.status === 'active') return presenceLabel(peer.presence, t)
  if (peer.status === 'disabled') return t('Отключён')
  if (peer.status === 'revoked') return t('Отозван')
  if (peer.status === 'pending') return t('Ожидает')
  return peer.status
}

function peerStatusTone(peer: Peer): string {
  if (peer.status === 'active') return presenceBadgeClass(peer.presence)
  if (peer.status === 'pending') return 'warn'
  return 'off'
}

export default function PeersPage() {
  const { network } = useOutletContext<LayoutContext>()
  const { t } = useI18n()
  const { requestStepUp } = useStepUp()
  const { data, error, loading, reload } = useAsync(
    async () => {
      if (!network) return null
      const [peers, groups, policies, routes, resources, resourceGroups] = await Promise.all([
        api.listPeers(network.id),
        api.listGroups(network.id),
        api.listPolicies(network.id),
        api.listRoutes(network.id),
        api.listResources(network.id),
        api.listResourceGroups(network.id),
      ])
      return {
        peers: peers.items,
        groups: groups.items,
        policies: policies.items,
        routes: routes.items,
        resources: resources.items,
        resourceGroups: resourceGroups.items,
      }
    },
    [network?.id],
  )
  const groups: Group[] = data?.groups ?? []
  const policies: Policy[] = data?.policies ?? []
  const routes: Route[] = data?.routes ?? []
  const resources: Resource[] = data?.resources ?? []
  const resourceGroups: ResourceGroup[] = data?.resourceGroups ?? []
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [osFilter, setOsFilter] = useState('')
  const [editing, setEditing] = useState<Peer | null>(null)
  const [cardPeer, setCardPeer] = useState<Peer | null>(null)
  const [configPeer, setConfigPeer] = useState<Peer | null>(null)
  const [logsPeer, setLogsPeer] = useState<Peer | null>(null)
  const [tokenPeer, setTokenPeer] = useState<{ peer: Peer; token: string } | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [menu, setMenu] = useState<{ peer: Peer; top: number; left: number } | null>(null)

  useEffect(() => {
    if (!menu) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMenu(null)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [menu])

  if (!network) return <NoNetwork />

  function openActionMenu(peer: Peer, event: MouseEvent<HTMLButtonElement>) {
    const rect = event.currentTarget.getBoundingClientRect()
    const width = 220
    const left = Math.max(8, Math.min(rect.right - width, window.innerWidth - width - 8))
    const top = Math.max(8, Math.min(rect.bottom + 6, window.innerHeight - 360))
    setMenu({ peer, top, left })
  }

  async function runAction(action: () => Promise<unknown>, successMessage?: string) {
    setActionError(null)
    setNotice(null)
    try {
      await action()
      if (successMessage) setNotice(successMessage)
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  async function rotate(peer: Peer) {
    if (
      !window.confirm(
        t('Выпустить новый токен для {name}? Старый токен перестанет работать.', {
          name: peer.name,
        }),
      )
    ) {
      return
    }
    setActionError(null)
    try {
      const stepUpToken = await requestStepUp()
      const result = await api.rotatePeerToken(network!.id, peer.id, stepUpToken)
      setTokenPeer({ peer, token: result.agent_token })
      await reload()
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    }
  }

  async function revoke(peer: Peer) {
    if (!window.confirm(t('Отозвать peer {name}?', { name: peer.name }))) return
    setActionError(null)
    setNotice(null)
    try {
      const stepUpToken = await requestStepUp()
      await api.revokePeer(network!.id, peer.id, stepUpToken)
      setNotice(t('Peer {name} отозван', { name: peer.name }))
      await reload()
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    }
  }

  async function purge(peer: Peer) {
    if (
      !window.confirm(
        t(
          'Удалить отозванного peer {name} навсегда? Сертификат будет навсегда добавлен в blocklist сети.',
          { name: peer.name },
        ),
      )
    ) {
      return
    }
    setActionError(null)
    setNotice(null)
    try {
      const stepUpToken = await requestStepUp()
      await api.purgePeer(network!.id, peer.id, stepUpToken)
      setNotice(t('Peer {name} удалён навсегда', { name: peer.name }))
      await reload()
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    }
  }

  const filtered = (data?.peers ?? []).filter((peer) => {
    if (statusFilter && peer.status !== statusFilter) return false
    if (osFilter && (peer.os ?? 'unknown') !== osFilter) return false
    if (!search) return true
    const q = search.toLowerCase()
    return (
      peer.name.toLowerCase().includes(q) ||
      peer.ip.includes(q) ||
      peer.dns_name.toLowerCase().includes(q)
    )
  })

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t("Peer'ы")}</h1>
          <p className="muted">{t('Управляемые хосты в сети {name}', { name: network.name })}</p>
        </div>
        <div className="head-actions">
          <Link className="btn btn-primary" to="/setup-keys">
            {t('Подключить peer')}
          </Link>
          <button className="btn" onClick={() => void reload()}>
            {t('Обновить')}
          </button>
        </div>
      </div>
      <ErrorBox error={actionError || error} />
      {notice ? <div className="notice-box">{notice}</div> : null}

      <div className="card">
        <div className="filters">
          <input
            aria-label={t('Поиск по имени, IP, DNS')}
            placeholder={t('Поиск по имени, IP, DNS')}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select
            aria-label={t('Все статусы')}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">{t('Все статусы')}</option>
            <option value="active">{t('активен')}</option>
            <option value="disabled">{t('Отключён')}</option>
            <option value="revoked">{t('Отозван')}</option>
            <option value="pending">{t('Ожидает')}</option>
          </select>
          <select
            aria-label={t('Все ОС')}
            value={osFilter}
            onChange={(e) => setOsFilter(e.target.value)}
          >
            <option value="">{t('Все ОС')}</option>
            <option value="linux">Linux</option>
            <option value="windows">Windows</option>
            <option value="unknown">{t('неизвестно')}</option>
          </select>
        </div>
        {loading && !data ? (
          <Loading />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t('Имя')}</th>
                  <th>IP</th>
                  <th>{t('Группы')}</th>
                  <th>{t('Роли')}</th>
                  <th>{t('Статус')}</th>
                  <th>{t('Последняя активность')}</th>
                  <th>{t('Сертификат')}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {filtered.map((peer) => (
                  <tr key={peer.id} className={peer.status === 'revoked' ? 'row-muted' : ''}>
                    <td>
                      <button className="link-btn" onClick={() => setCardPeer(peer)}>
                        {peer.name}
                      </button>
                      {peer.dns_name && peer.dns_name !== peer.name ? (
                        <div className="muted small mono">{peer.dns_name}</div>
                      ) : null}
                      {peer.last_error ? (
                        <div className="error-inline small" title={peer.last_error}>
                          {peer.agent_status || 'error'}: {peer.last_error.slice(0, 80)}
                        </div>
                      ) : null}
                      {peer.drift_detected ? (
                        <div
                          className="error-inline small"
                          title={peer.drift_files?.join(', ') || 'drift'}
                        >
                          drift: {peer.drift_files?.join(', ') || 'detected'}
                        </div>
                      ) : null}
                    </td>
                    <td className="mono nowrap">{peer.ip}</td>
                    <td>
                      {peer.group_ids.length === 0
                        ? '—'
                        : peer.group_ids
                            .map((id) => groups.find((g) => g.id === id)?.name ?? `#${id}`)
                            .map((name) => (
                              <span className="badge" key={name}>
                                {name}
                              </span>
                            ))}
                    </td>
                    <td>
                      {peer.is_lighthouse ? <span className="badge">lighthouse</span> : null}
                      {peer.is_relay ? <span className="badge">relay</span> : null}
                      {!peer.is_lighthouse && !peer.is_relay ? '—' : null}
                    </td>
                    <td>
                      <span className={`badge badge-${peerStatusTone(peer)}`}>
                        {peerStatusLabel(peer, t)}
                      </span>
                      {peer.os ? (
                        <div
                          className="muted small mono"
                          title={[peer.os_version, peer.kernel_version].filter(Boolean).join(' · ')}
                        >
                          {peer.os}{peer.arch ? `/${peer.arch}` : ''}
                        </div>
                      ) : null}
                    </td>
                    <td className="small nowrap" title={formatDate(peer.last_seen)}>
                      {formatShortDate(peer.last_seen)}
                    </td>
                    <td className="small nowrap" title={formatDate(peer.valid_until)}>
                      {formatShortDate(peer.valid_until)}
                    </td>
                    <td className="actions actions-compact">
                      <button className="btn btn-sm" onClick={() => setCardPeer(peer)}>
                        {t('Карточка')}
                      </button>
                      <button
                        className="icon-btn row-menu-btn"
                        aria-label={t('Действия')}
                        title={t('Действия')}
                        aria-haspopup="menu"
                        aria-expanded={menu?.peer.id === peer.id}
                        onClick={(event) => openActionMenu(peer, event)}
                      >
                        ⋮
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {menu ? (
        <>
          <div className="row-menu-backdrop" onClick={() => setMenu(null)} />
          <div
            className="row-menu"
            role="menu"
            aria-label={t('Действия')}
            style={{ top: menu.top, left: menu.left }}
          >
            <button
              className="row-menu-item"
              role="menuitem"
              onClick={() => {
                const peer = menu.peer
                setMenu(null)
                setCardPeer(peer)
              }}
            >
              {t('Карточка')}
            </button>
            <button
              className="row-menu-item"
              role="menuitem"
              onClick={() => {
                const peer = menu.peer
                setMenu(null)
                setEditing(peer)
              }}
            >
              {t('Изменить')}
            </button>
            <button
              className="row-menu-item"
              role="menuitem"
              onClick={() => {
                const peer = menu.peer
                setMenu(null)
                setConfigPeer(peer)
              }}
            >
              {t('Конфиг')}
            </button>
            <button
              className="row-menu-item"
              role="menuitem"
              onClick={() => {
                const peer = menu.peer
                setMenu(null)
                setLogsPeer(peer)
              }}
            >
              {t('Логи')}
            </button>
            {menu.peer.status !== 'revoked' ? (
              <>
                <div className="row-menu-sep" />
                {menu.peer.status === 'active' ? (
                  <button
                    className="row-menu-item"
                    role="menuitem"
                    onClick={() => {
                      const peer = menu.peer
                      setMenu(null)
                      void runAction(
                        () => api.disablePeer(network.id, peer.id),
                        t('Peer {name} отключён', { name: peer.name }),
                      )
                    }}
                  >
                    {t('Отключить')}
                  </button>
                ) : null}
                {menu.peer.status === 'disabled' ? (
                  <button
                    className="row-menu-item"
                    role="menuitem"
                    onClick={() => {
                      const peer = menu.peer
                      setMenu(null)
                      void runAction(
                        () => api.enablePeer(network.id, peer.id),
                        t('Peer {name} включён', { name: peer.name }),
                      )
                    }}
                  >
                    {t('Включить')}
                  </button>
                ) : null}
                <button
                  className="row-menu-item"
                  role="menuitem"
                  onClick={() => {
                    const peer = menu.peer
                    setMenu(null)
                    if (
                      window.confirm(
                        t(
                          'Перевыпустить сертификат для {name}? Агент получит новый сертификат при следующем опросе.',
                          { name: peer.name },
                        ),
                      )
                    ) {
                      void runAction(
                        () => api.reissuePeerCert(network.id, peer.id),
                        t('Сертификат {name} перевыпущен', { name: peer.name }),
                      )
                    }
                  }}
                >
                  {t('Сертификат')}
                </button>
                <button
                  className="row-menu-item"
                  role="menuitem"
                  onClick={() => {
                    const peer = menu.peer
                    setMenu(null)
                    void rotate(peer)
                  }}
                >
                  {t('Токен')}
                </button>
                <div className="row-menu-sep" />
                <button
                  className="row-menu-item danger"
                  role="menuitem"
                  onClick={() => {
                    const peer = menu.peer
                    setMenu(null)
                    void revoke(peer)
                  }}
                >
                  {t('Отозвать')}
                </button>
              </>
            ) : (
              <>
                <div className="row-menu-sep" />
                <button
                  className="row-menu-item danger"
                  role="menuitem"
                  onClick={() => {
                    const peer = menu.peer
                    setMenu(null)
                    void purge(peer)
                  }}
                >
                  {t('Удалить навсегда')}
                </button>
              </>
            )}
          </div>
        </>
      ) : null}

      {editing ? (
        <EditPeerModal
          networkId={network.id}
          peer={editing}
          groups={groups}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            void reload()
          }}
        />
      ) : null}

      {cardPeer ? (
        <Modal
          title={t("Карточка peer'а: {name}", { name: cardPeer.name })}
          onClose={() => setCardPeer(null)}
          wide
        >
          <PeerCardContent
            peer={cardPeer}
            groups={groups}
            policies={policies}
            routes={routes}
            resources={resources}
            resourceGroups={resourceGroups}
            network={network}
          />
        </Modal>
      ) : null}

      {configPeer ? (
        <PeerConfigModal
          networkId={network.id}
          peer={configPeer}
          onClose={() => setConfigPeer(null)}
        />
      ) : null}

      {logsPeer ? (
        <LogsModal
          networkId={network.id}
          peer={logsPeer}
          onClose={() => setLogsPeer(null)}
        />
      ) : null}

      {tokenPeer ? (
        <TokenModal
          peer={tokenPeer.peer}
          token={tokenPeer.token}
          onClose={() => setTokenPeer(null)}
        />
      ) : null}
    </div>
  )
}

function LogsModal({
  networkId,
  peer,
  onClose,
}: {
  networkId: number
  peer: Peer
  onClose: () => void
}) {
  const { t } = useI18n()
  const { requestStepUp } = useStepUp()
  const { data, error, loading, reload } = useAsync(
    () => api.getPeerLogs(networkId, peer.id),
    [networkId, peer.id],
  )
  const lines = (data as { lines: string[] } | null)?.lines ?? []
  return (
    <Modal title={t('Логи агента: {name}', { name: peer.name })} onClose={onClose} wide>
      <div className="head-actions" style={{ marginBottom: 12 }}>
        <button className="btn btn-sm" onClick={() => void reload()}>
          {t('Обновить')}
        </button>
      </div>
      <ErrorBox error={error} />
      {loading && !data ? (
        <Loading />
      ) : lines.length === 0 ? (
        <p className="muted">
          {t('Логов пока нет. Агент отправит их при следующем heartbeat (версия 0.3.0+).')}
        </p>
      ) : (
        <pre
          className="mono small"
          style={{
            maxHeight: '60vh',
            overflow: 'auto',
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
            margin: 0,
          }}
        >
          {lines.join('\n')}
        </pre>
      )}
      <p className="muted small" style={{ marginTop: 12 }}>
        {t("Полный лог на peer'е:")} <span className="mono">journalctl -u nebula-agent</span>
        {' '}{t('(или файл, если выбран file-таргет).')}
      </p>
    </Modal>
  )
}

function EditPeerModal({
  networkId,
  peer,
  groups,
  onClose,
  onSaved,
}: {
  networkId: number
  peer: Peer
  groups: Group[]
  onClose: () => void
  onSaved: () => void
}) {
  const { t } = useI18n()
  const [name, setName] = useState(peer.name)
  const [dnsName, setDnsName] = useState(peer.dns_name)
  const [groupIds, setGroupIds] = useState<number[]>(peer.group_ids)
  const [isLighthouse, setIsLighthouse] = useState(peer.is_lighthouse)
  const [isRelay, setIsRelay] = useState(peer.is_relay)
  const [endpoint, setEndpoint] = useState(peer.lighthouse_endpoint ?? '')
  const [error, setError] = useState<unknown>(null)

  function toggleGroup(id: number) {
    setGroupIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  async function save(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      await api.updatePeer(networkId, peer.id, {
        name,
        dns_name: dnsName,
        group_ids: groupIds,
        is_lighthouse: isLighthouse,
        is_relay: isRelay,
        lighthouse_endpoint: endpoint.trim() || null,
      })
      onSaved()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <Modal title={`Peer ${peer.name}`} onClose={onClose} wide>
      <form className="form-grid" onSubmit={save}>
        <ErrorBox error={error} />
        <p className="muted">
          IP: <span className="mono">{peer.ip}</span> · {t('версия состояния:')}{' '}
          {peer.applied_state_version ?? '—'}
        </p>
        <label>
          {t('Имя')}
          <input value={name} onChange={(e) => setName(e.target.value)} required />
        </label>
        <label>
          {t('DNS-имя')}
          <input
            value={dnsName}
            onChange={(e) => setDnsName(e.target.value)}
            pattern="[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
            required
          />
        </label>
        <div className="field-group">
          <span className="field-label">{t('Группы')}</span>
          <div className="checkbox-list">
            {groups.map((g) => (
              <label key={g.id} className="checkbox-label">
                <input
                  type="checkbox"
                  checked={groupIds.includes(g.id)}
                  onChange={() => toggleGroup(g.id)}
                />
                {g.name}
              </label>
            ))}
          </div>
        </div>
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={isLighthouse}
            onChange={(e) => setIsLighthouse(e.target.checked)}
          />
          Lighthouse
        </label>
        <label>
          Lighthouse endpoint (host:port)
          <input
            value={endpoint}
            onChange={(e) => setEndpoint(e.target.value)}
            placeholder="vpn.example.com:4242"
            required={isLighthouse}
          />
        </label>
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={isRelay}
            onChange={(e) => setIsRelay(e.target.checked)}
          />
          Relay
        </label>
        <div className="form-actions">
          <button className="btn" type="button" onClick={onClose}>
            {t('Отмена')}
          </button>
          <button className="btn btn-primary" type="submit">
            {t('Сохранить')}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function PeerConfigModal({
  networkId,
  peer,
  onClose,
}: {
  networkId: number
  peer: Peer
  onClose: () => void
}) {
  const { data, error, loading } = useAsync<PeerConfig | null>(
    async () => (await api.peerConfig(networkId, peer.id)) as PeerConfig,
    [networkId, peer.id],
  )
  return (
    <Modal title={`Desired state: ${peer.name}`} onClose={onClose} wide>
      <ErrorBox error={error} />
      {loading && !data ? (
        <Loading />
      ) : data ? (
        <>
          <p className="muted">
            state version: {data.state_version} · hash:{' '}
            <span className="mono small">{data.state_hash}</span>
          </p>
          <h3>Nebula config</h3>
          <pre className="code-block">{data.nebula_config}</pre>
          <h3>OS actions</h3>
          <pre className="code-block">{JSON.stringify(data.os, null, 2)}</pre>
        </>
      ) : null}
    </Modal>
  )
}

function TokenModal({
  peer,
  token,
  onClose,
}: {
  peer: Peer
  token: string
  onClose: () => void
}) {
  const { t } = useI18n()
  return (
    <Modal title={t('Новый токен {name}', { name: peer.name })} onClose={onClose} wide>
      <p className="warn-box">
        {t('Токен показывается один раз. Обновите конфиг агента вручную.')}
      </p>
      <div className="code-line mono small">{token}</div>
      <div className="form-actions">
        <button className="btn btn-primary" onClick={onClose}>
          {t('Готово')}
        </button>
      </div>
    </Modal>
  )
}
