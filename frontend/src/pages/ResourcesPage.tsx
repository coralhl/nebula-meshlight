import { useState, type FormEvent } from 'react'
import { useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type { Peer, Resource, ResourceGroup, ResourceKind } from '../types'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, Modal, NoNetwork, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

export default function ResourcesPage() {
  const { t } = useI18n()
  const { network } = useOutletContext<LayoutContext>()
  const { data, error, loading, reload } = useAsync(
    async () => {
      if (!network) return null
      const [resources, groups, peers] = await Promise.all([
        api.listResources(network.id),
        api.listResourceGroups(network.id),
        api.listPeers(network.id),
      ])
      return {
        resources: resources.items,
        groups: groups.items,
        peers: peers.items,
      }
    },
    [network?.id],
  )
  const groups: ResourceGroup[] = data?.groups ?? []
  const peers: Peer[] = data?.peers ?? []
  const [editing, setEditing] = useState<Resource | null>(null)
  const [editingGroup, setEditingGroup] = useState<ResourceGroup | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)

  if (!network) return <NoNetwork />

  async function reissue(peerId: number) {
    try {
      await api.reissuePeerCert(network!.id, peerId)
    } catch (err) {
      setActionError(err)
    }
  }

  async function onDelete(resource: Resource) {
    if (!window.confirm(t('Удалить ресурс «{name}»?', { name: resource.name }))) return
    setActionError(null)
    setNotice(null)
    try {
      await api.deleteResource(network!.id, resource.id)
      await reissue(resource.via_peer_id)
      setNotice(t('Ресурс {name} удалён', { name: resource.name }))
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  async function onDeleteGroup(group: ResourceGroup) {
    if (!window.confirm(t('Удалить группу ресурсов «{name}»?', { name: group.name }))) return
    setActionError(null)
    setNotice(null)
    try {
      await api.deleteResourceGroup(network!.id, group.id)
      setNotice(t('Группа ресурсов {name} удалена', { name: group.name }))
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Ресурсы')}</h1>
          <p className="muted">
            {t("Подсети и отдельные IP за routing peer'ами. Доступ выдаётся политиками.")}
          </p>
        </div>
        <button className="btn" onClick={() => void reload()}>
          {t('Обновить')}
        </button>
      </div>
      <ErrorBox error={actionError || error} />
      {notice ? <div className="notice-box">{notice}</div> : null}

      <details className="card create-details">
        <summary>{t('Создать ресурс')}</summary>
        
        <ResourceForm
          networkId={network.id}
          peers={peers}
          groups={groups}
          onReissue={reissue}
          onSaved={() => void reload()}
        />
      </details>

      <div className="card">
        <h2>{t('Список ресурсов')}</h2>
        {loading && !data ? (
          <Loading />
        ) : (data?.resources ?? []).length === 0 ? (
          <p className="muted">{t('Ресурсов пока нет.')}</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t('Имя')}</th>
                  <th>{t('Тип')}</th>
                  <th>{t('Адрес')}</th>
                  <th>Routing peer</th>
                  <th>{t('Группы')}</th>
                  <th>{t('Вкл.')}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {(data?.resources ?? []).map((resource) => (
                  <tr key={resource.id}>
                    <td>{resource.name}</td>
                    <td>
                      <span className="badge">{resource.kind}</span>
                    </td>
                    <td className="mono">{resource.value}</td>
                    <td>
                      {peers.find((p) => p.id === resource.via_peer_id)?.name ??
                        `#${resource.via_peer_id}`}
                    </td>
                    <td>
                      {resource.resource_group_ids.length === 0
                        ? '—'
                        : resource.resource_group_ids
                            .map((id) => groups.find((g) => g.id === id)?.name ?? `#${id}`)
                            .join(', ')}
                    </td>
                    <td>{resource.enabled ? t('да') : t('нет')}</td>
                    <td className="actions">
                      <button className="btn btn-sm" onClick={() => setEditing(resource)}>
                        {t('Изменить')}
                      </button>
                      <button className="btn btn-sm btn-danger" onClick={() => void onDelete(resource)}>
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

      <div className="card">
        <h2>{t('Группы ресурсов')}</h2>
        <details className="create-details resource-group-create">
          <summary>{t('Создать группу ресурсов')}</summary>
          <ResourceGroupForm networkId={network.id} onSaved={() => void reload()} />
        </details>
        {(groups.length ?? 0) > 0 ? (
          <div className="table-wrap">
          <table style={{ marginTop: 14 }}>
            <thead>
              <tr>
                <th>{t('Имя')}</th>
                <th>{t('Описание')}</th>
                <th>{t('Ресурсов')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {groups.map((group) => (
                <tr key={group.id}>
                  <td>
                    <span className="badge">{group.name}</span>
                  </td>
                  <td>{group.description || '—'}</td>
                  <td>{group.resource_count}</td>
                  <td className="actions">
                    <button className="btn btn-sm" onClick={() => setEditingGroup(group)}>
                      {t('Изменить')}
                    </button>
                    <button
                      className="btn btn-sm btn-danger"
                      onClick={() => void onDeleteGroup(group)}
                    >
                      {t('Удалить')}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        ) : null}
      </div>

      {editing ? (
        <Modal title={t('Ресурс {name}', { name: editing.name })} onClose={() => setEditing(null)} wide>
          <ResourceForm
            networkId={network.id}
            peers={peers}
            groups={groups}
            initial={editing}
            onReissue={reissue}
            onCancel={() => setEditing(null)}
            onSaved={() => {
              setEditing(null)
              void reload()
            }}
          />
        </Modal>
      ) : null}

      {editingGroup ? (
        <Modal title={t('Группа ресурсов {name}', { name: editingGroup.name })} onClose={() => setEditingGroup(null)}>
          <EditResourceGroupForm
            networkId={network.id}
            group={editingGroup}
            onCancel={() => setEditingGroup(null)}
            onSaved={() => {
              setEditingGroup(null)
              void reload()
            }}
          />
        </Modal>
      ) : null}
    </div>
  )
}

function ResourceForm({
  networkId,
  peers,
  groups,
  initial,
  onSaved,
  onCancel,
  onReissue,
}: {
  networkId: number
  peers: Peer[]
  groups: ResourceGroup[]
  initial?: Resource
  onSaved: () => void
  onCancel?: () => void
  onReissue: (peerId: number) => Promise<void>
}) {
  const { t } = useI18n()
  const [name, setName] = useState(initial?.name ?? '')
  const [description, setDescription] = useState(initial?.description ?? '')
  const [kind, setKind] = useState<ResourceKind>(initial?.kind ?? 'cidr')
  const [value, setValue] = useState(initial?.value ?? '')
  const [viaPeer, setViaPeer] = useState(initial?.via_peer_id ? String(initial.via_peer_id) : '')
  const [groupIds, setGroupIds] = useState<number[]>(initial?.resource_group_ids ?? [])
  const [enabled, setEnabled] = useState(initial?.enabled ?? true)
  const [error, setError] = useState<unknown>(null)

  const activePeers = peers.filter((p) => p.status !== 'revoked')

  function toggleGroup(id: number) {
    setGroupIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      const viaIds = [Number(viaPeer)]
      if (initial) {
        if (initial.via_peer_id !== Number(viaPeer)) viaIds.push(initial.via_peer_id)
        await api.updateResource(networkId, initial.id, {
          name,
          description: description.trim() || null,
          value: value.trim(),
          via_peer_id: Number(viaPeer),
          resource_group_ids: groupIds,
          enabled,
        })
      } else {
        await api.createResource(networkId, {
          name,
          description: description.trim() || null,
          kind,
          value: value.trim(),
          via_peer_id: Number(viaPeer),
          resource_group_ids: groupIds,
          enabled,
        })
      }
      for (const id of viaIds) {
        await onReissue(id)
      }
      if (!initial) {
        setName('')
        setDescription('')
        setValue('')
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
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Berlin LAN"
          required
        />
      </label>
      <label>
        {t('Описание')}
        <input value={description} onChange={(e) => setDescription(e.target.value)} />
      </label>
      <label>
        {t('Тип')}
        <select
          value={kind}
          onChange={(e) => setKind(e.target.value as ResourceKind)}
          disabled={!!initial}
        >
          <option value="cidr">{t('CIDR (подсеть)')}</option>
          <option value="ip">{t('IP (один адрес)')}</option>
        </select>
      </label>
      <label>
        {kind === 'cidr' ? 'CIDR' : 'IPv4'}
        <input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={kind === 'cidr' ? '192.168.10.0/24' : '192.168.10.25'}
          required
        />
      </label>
      <label>
        Routing peer (gateway)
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
        <span className="field-label">{t('Группы ресурсов')}</span>
        <div className="checkbox-list">
          {groups.length === 0 ? (
            <span className="muted small">{t('Групп ресурсов пока нет')}</span>
          ) : (
            groups.map((g) => (
              <label key={g.id} className="checkbox-label">
                <input
                  type="checkbox"
                  checked={groupIds.includes(g.id)}
                  onChange={() => toggleGroup(g.id)}
                />
                {g.name}
              </label>
            ))
          )}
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
          {initial ? t('Сохранить') : t('Создать ресурс')}
        </button>
      </div>
    </form>
  )
}

function ResourceGroupForm({
  networkId,
  onSaved,
}: {
  networkId: number
  onSaved: () => void
}) {
  const { t } = useI18n()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [error, setError] = useState<unknown>(null)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      await api.createResourceGroup(networkId, {
        name,
        description: description.trim() || null,
      })
      setName('')
      setDescription('')
      onSaved()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <form className="form-grid" onSubmit={onSubmit}>
      <ErrorBox error={error} />
      <label>
        {t('Имя группы')}
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Internal Apps"
          required
        />
      </label>
      <label>
        {t('Описание')}
        <input value={description} onChange={(e) => setDescription(e.target.value)} />
      </label>
      <div className="form-actions">
        <button className="btn btn-primary" type="submit">
          {t('Создать группу')}
        </button>
      </div>
    </form>
  )
}

function EditResourceGroupForm({
  networkId,
  group,
  onSaved,
  onCancel,
}: {
  networkId: number
  group: ResourceGroup
  onSaved: () => void
  onCancel: () => void
}) {
  const { t } = useI18n()
  const [name, setName] = useState(group.name)
  const [description, setDescription] = useState(group.description ?? '')
  const [error, setError] = useState<unknown>(null)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      await api.updateResourceGroup(networkId, group.id, {
        name,
        description: description.trim() || null,
      })
      onSaved()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <form className="form-stack" onSubmit={onSubmit}>
      <ErrorBox error={error} />
      <label>
        {t('Имя')}
        <input value={name} onChange={(e) => setName(e.target.value)} required />
      </label>
      <label>
        {t('Описание')}
        <input value={description} onChange={(e) => setDescription(e.target.value)} />
      </label>
      <div className="form-actions">
        <button className="btn" type="button" onClick={onCancel}>
          {t('Отмена')}
        </button>
        <button className="btn btn-primary" type="submit">
          {t('Сохранить')}
        </button>
      </div>
    </form>
  )
}
