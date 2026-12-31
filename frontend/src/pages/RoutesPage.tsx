import { useState, type FormEvent } from 'react'
import { useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type { Group, Peer, Route } from '../types'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, Modal, NoNetwork, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

export default function RoutesPage() {
  const { t } = useI18n()
  const { network } = useOutletContext<LayoutContext>()
  const { data, error, loading, reload } = useAsync(
    async () => {
      if (!network) return null
      const [routes, groups, peers] = await Promise.all([
        api.listRoutes(network.id),
        api.listGroups(network.id),
        api.listPeers(network.id),
      ])
      return { routes: routes.items, groups: groups.items, peers: peers.items }
    },
    [network?.id],
  )
  const groups: Group[] = data?.groups ?? []
  const peers: Peer[] = data?.peers ?? []
  const [editing, setEditing] = useState<Route | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)

  if (!network) return <NoNetwork />

  async function reissue(peerId: number) {
    try {
      await api.reissuePeerCert(network!.id, peerId)
    } catch (err) {
      setActionError(err)
    }
  }

  async function onDelete(route: Route) {
    if (!window.confirm(t('Удалить маршрут «{name}»?', { name: route.name }))) return
    setActionError(null)
    try {
      await api.deleteRoute(network!.id, route.id)
      await reissue(route.via_peer_id)
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Exit-узлы')}</h1>
          <p className="muted">{t('Exit node (0.0.0.0/0) через gateway peer')}</p>
        </div>
      </div>
      <ErrorBox error={actionError || error} />

      <details className="card create-details">
        <summary>{t('Создать exit node')}</summary>
        
        <RouteForm
          networkId={network.id}
          groups={groups}
          peers={peers}
          onSaved={() => void reload()}
          onReissue={reissue}
        />
      </details>

      <div className="card">
        <h2>{t('Список exit nodes')}</h2>
        {loading && !data ? (
          <Loading />
        ) : (
          <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t('Имя')}</th>
                <th>{t('Тип')}</th>
                <th>CIDR</th>
                <th>Via peer</th>
                <th>{t('Группы')}</th>
                <th>{t('Вкл.')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(data?.routes ?? []).map((route) => (
                <tr key={route.id}>
                  <td>{route.name}</td>
                  <td>
                    <span className="badge">{route.kind}</span>
                  </td>
                  <td className="mono">{route.kind === 'exit' ? '0.0.0.0/0' : route.cidr}</td>
                  <td>{peers.find((p) => p.id === route.via_peer_id)?.name ?? `#${route.via_peer_id}`}</td>
                  <td>
                    {route.group_ids.length === 0
                      ? t('все peer’ы')
                      : route.group_ids
                          .map((id) => groups.find((g) => g.id === id)?.name ?? `#${id}`)
                          .join(', ')}
                  </td>
                  <td>{route.enabled ? t('да') : t('нет')}</td>
                  <td className="actions">
                    <button className="btn btn-sm" onClick={() => setEditing(route)}>
                      {t('Изменить')}
                    </button>
                    <button className="btn btn-sm btn-danger" onClick={() => void onDelete(route)}>
                      {t('Удалить')}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        )}
      </div>

      {editing ? (
        <Modal title={t('Маршрут {name}', { name: editing.name })} onClose={() => setEditing(null)} wide>
          <RouteForm
            networkId={network.id}
            groups={groups}
            peers={peers}
            initial={editing}
            onCancel={() => setEditing(null)}
            onReissue={reissue}
            onSaved={() => {
              setEditing(null)
              void reload()
            }}
          />
        </Modal>
      ) : null}
    </div>
  )
}

function RouteForm({
  networkId,
  groups,
  peers,
  initial,
  onSaved,
  onCancel,
  onReissue,
}: {
  networkId: number
  groups: Group[]
  peers: Peer[]
  initial?: Route
  onSaved: () => void
  onCancel?: () => void
  onReissue: (peerId: number) => Promise<void>
}) {
  const { t } = useI18n()
  const [name, setName] = useState(initial?.name ?? '')
  const [description, setDescription] = useState(initial?.description ?? '')
  const [viaPeer, setViaPeer] = useState(
    initial?.via_peer_id ? String(initial.via_peer_id) : '',
  )
  const [groupIds, setGroupIds] = useState<number[]>(initial?.group_ids ?? [])
  const [enabled, setEnabled] = useState(initial?.enabled ?? true)
  const [error, setError] = useState<unknown>(null)

  const activePeers = peers.filter((p) => p.status !== 'revoked')

  function toggleGroup(id: number) {
    setGroupIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    const payload = {
      name,
      description: description.trim() || null,
      cidr: null,
      via_peer_id: Number(viaPeer),
      group_ids: groupIds,
      enabled,
    }
    try {
      let viaIds: number[] = [Number(viaPeer)]
      if (initial) {
        if (initial.via_peer_id !== Number(viaPeer)) {
          viaIds.push(initial.via_peer_id)
        }
        await api.updateRoute(networkId, initial.id, payload)
      } else {
        await api.createRoute(networkId, { ...payload, kind: 'exit' })
      }
      for (const id of viaIds) {
        await onReissue(id)
      }
      if (!initial) {
        setName('')
        setDescription('')
        setViaPeer('')
        setGroupIds([])
      }
      onSaved()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <form className="form-grid" onSubmit={onSubmit}>
      <ErrorBox error={error} />
      <label>
        {t('Имя')}
        <input value={name} onChange={(e) => setName(e.target.value)} required />
      </label>
      <label>
        {t('Описание')}
        <input value={description} onChange={(e) => setDescription(e.target.value)} />
      </label>
      <label>
        Via peer (gateway)
        <select value={viaPeer} onChange={(e) => setViaPeer(e.target.value)} required>
          <option value="">{t('— выберите peer —')}</option>
          {activePeers.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({p.ip})
            </option>
          ))}
        </select>
      </label>
      <div className="field-group">
        <span className="field-label">{t('Группы распространения (обязательно)')}</span>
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
          checked={enabled}
          onChange={(e) => setEnabled(e.target.checked)}
        />
        {t('Включён')}
      </label>
      <div className="form-actions">
        {onCancel ? (
          <button className="btn" type="button" onClick={onCancel}>
            {t('Отмена')}
          </button>
        ) : null}
        <button className="btn btn-primary" type="submit">
          {initial ? t('Сохранить') : t('Создать exit node')}
        </button>
      </div>
    </form>
  )
}
