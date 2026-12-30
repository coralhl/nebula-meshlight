import { useState, type FormEvent } from 'react'
import { useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type {
  Group,
  Policy,
  PolicyDestinationType,
  PolicyProto,
  Resource,
  ResourceGroup,
} from '../types'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, Modal, NoNetwork, groupLabel, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

function portsToText(proto: PolicyProto, ports: string[]): string {
  if (proto === 'icmp') return ''
  if (proto === 'any') return 'any'
  return ports.join(', ')
}

function textToPorts(proto: PolicyProto, text: string): string[] {
  if (proto === 'icmp') return []
  if (proto === 'any') return ['any']
  return text
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)
}

function destinationLabel(
  policy: Policy,
  groups: Group[],
  resources: Resource[],
  resourceGroups: ResourceGroup[],
): string {
  if (policy.destination_type === 'resource') {
    return resources.find((r) => r.id === policy.resource_id)?.name ?? `#${policy.resource_id}`
  }
  if (policy.destination_type === 'resource_group') {
    return (
      resourceGroups.find((g) => g.id === policy.resource_group_id)?.name ??
      `#${policy.resource_group_id}`
    )
  }
  return groupLabel(policy.dest_group_id, groups)
}

export default function PoliciesPage() {
  const { t } = useI18n()
  const { network } = useOutletContext<LayoutContext>()
  const { data, error, loading, reload } = useAsync(
    async () => {
      if (!network) return null
      const [policies, groups, resources, resourceGroups] = await Promise.all([
        api.listPolicies(network.id),
        api.listGroups(network.id),
        api.listResources(network.id),
        api.listResourceGroups(network.id),
      ])
      return {
        policies: policies.items,
        groups: groups.items,
        resources: resources.items,
        resourceGroups: resourceGroups.items,
      }
    },
    [network?.id],
  )
  const groups: Group[] = data?.groups ?? []
  const resources: Resource[] = data?.resources ?? []
  const resourceGroups: ResourceGroup[] = data?.resourceGroups ?? []
  const [editing, setEditing] = useState<Policy | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)

  if (!network) return <NoNetwork />

  async function onDelete(policy: Policy) {
    if (!window.confirm(t('Удалить политику «{name}»?', { name: policy.name }))) return
    setActionError(null)
    try {
      await api.deletePolicy(network!.id, policy.id)
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  async function onToggle(policy: Policy) {
    setActionError(null)
    try {
      await api.updatePolicy(network!.id, policy.id, { enabled: !policy.enabled })
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Политики')}</h1>
          <p className="muted">
            {t('Направленные правила доступа: peer-группы, ресурсы и группы ресурсов')}
          </p>
        </div>
      </div>
      <ErrorBox error={actionError || error} />

      <details className="card create-details">
        <summary>{t('Создать политику')}</summary>
        
        <PolicyForm
          networkId={network.id}
          groups={groups}
          resources={resources}
          resourceGroups={resourceGroups}
          onSaved={() => void reload()}
        />
      </details>

      <div className="card">
        <h2>{t('Список политик')}</h2>
        {loading && !data ? (
          <Loading />
        ) : (
          <table>
            <thead>
              <tr>
                <th>{t('Имя')}</th>
                <th>Source</th>
                <th>Dest</th>
                <th>Proto</th>
                <th>Ports</th>
                <th>{t('Вкл.')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(data?.policies ?? []).map((policy) => (
                <tr key={policy.id}>
                  <td>{policy.name}</td>
                  <td>
                    <span className="badge">{groupLabel(policy.source_group_id, groups)}</span>
                  </td>
                  <td>
                    <span className="badge">
                      {destinationLabel(policy, groups, resources, resourceGroups)}
                    </span>
                  </td>
                  <td>{policy.proto}</td>
                  <td className="mono">
                    {policy.proto === 'icmp' ? '—' : policy.ports.join(', ')}
                  </td>
                  <td>
                    <button className="link-btn" onClick={() => void onToggle(policy)}>
                      {policy.enabled ? t('да') : t('нет')}
                    </button>
                  </td>
                  <td className="actions">
                    <button className="btn btn-sm" onClick={() => setEditing(policy)}>
                      {t('Изменить')}
                    </button>
                    <button className="btn btn-sm btn-danger" onClick={() => void onDelete(policy)}>
                      {t('Удалить')}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {editing ? (
        <Modal title={t('Политика {name}', { name: editing.name })} onClose={() => setEditing(null)} wide>
          <PolicyForm
            networkId={network.id}
            groups={groups}
            resources={resources}
            resourceGroups={resourceGroups}
            initial={editing}
            onCancel={() => setEditing(null)}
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

function PolicyForm({
  networkId,
  groups,
  resources,
  resourceGroups,
  initial,
  onSaved,
  onCancel,
}: {
  networkId: number
  groups: Group[]
  resources: Resource[]
  resourceGroups: ResourceGroup[]
  initial?: Policy
  onSaved: () => void
  onCancel?: () => void
}) {
  const { t } = useI18n()
  const [name, setName] = useState(initial?.name ?? '')
  const [description, setDescription] = useState(initial?.description ?? '')
  const [enabled, setEnabled] = useState(initial?.enabled ?? true)
  const [source, setSource] = useState(initial?.source_group_id ? String(initial.source_group_id) : '')
  const [destType, setDestType] = useState<PolicyDestinationType>(
    initial?.destination_type ?? 'peer_group',
  )
  const [destGroup, setDestGroup] = useState(initial?.dest_group_id ? String(initial.dest_group_id) : '')
  const [resourceId, setResourceId] = useState(initial?.resource_id ? String(initial.resource_id) : '')
  const [resourceGroupId, setResourceGroupId] = useState(
    initial?.resource_group_id ? String(initial.resource_group_id) : '',
  )
  const [proto, setProto] = useState<PolicyProto>(initial?.proto ?? 'tcp')
  const [portsText, setPortsText] = useState(
    initial ? portsToText(initial.proto, initial.ports) : '',
  )
  const [error, setError] = useState<unknown>(null)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    const payload = {
      name,
      description: description.trim() || null,
      enabled,
      source_group_id: source ? Number(source) : null,
      destination_type: destType,
      dest_group_id: destType === 'peer_group' && destGroup ? Number(destGroup) : null,
      resource_id: destType === 'resource' && resourceId ? Number(resourceId) : null,
      resource_group_id:
        destType === 'resource_group' && resourceGroupId ? Number(resourceGroupId) : null,
      proto,
      ports: textToPorts(proto, portsText),
    }
    try {
      if (initial) {
        await api.updatePolicy(networkId, initial.id, payload)
      } else {
        await api.createPolicy(networkId, payload)
        setName('')
        setDescription('')
        setSource('')
        setDestGroup('')
        setResourceId('')
        setResourceGroupId('')
        setPortsText(proto === 'icmp' ? '' : proto === 'any' ? 'any' : '')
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
        {t('Source группа')}
        <select value={source} onChange={(e) => setSource(e.target.value)}>
          <option value="">any</option>
          {groups.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        {t('Тип назначения')}
        <select
          value={destType}
          onChange={(e) => setDestType(e.target.value as PolicyDestinationType)}
        >
          <option value="peer_group">{t('Peer-группа')}</option>
          <option value="resource">{t('Ресурс')}</option>
          <option value="resource_group">{t('Группа ресурсов')}</option>
        </select>
      </label>
      {destType === 'peer_group' ? (
        <label>
          {t('Dest группа')}
          <select value={destGroup} onChange={(e) => setDestGroup(e.target.value)}>
            <option value="">any</option>
            {groups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>
        </label>
      ) : destType === 'resource' ? (
        <label>
          {t('Ресурс')}
          <select value={resourceId} onChange={(e) => setResourceId(e.target.value)} required>
            <option value="">{t('— выберите ресурс —')}</option>
            {resources.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name} ({r.value})
              </option>
            ))}
          </select>
        </label>
      ) : (
        <label>
          {t('Группа ресурсов')}
          <select
            value={resourceGroupId}
            onChange={(e) => setResourceGroupId(e.target.value)}
            required
          >
            <option value="">{t('— выберите группу —')}</option>
            {resourceGroups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        {t('Протокол')}
        <select
          value={proto}
          onChange={(e) => {
            const next = e.target.value as PolicyProto
            setProto(next)
            setPortsText(portsToText(next, []))
          }}
        >
          <option value="tcp">tcp</option>
          <option value="udp">udp</option>
          <option value="icmp">icmp</option>
          <option value="any">any</option>
        </select>
      </label>
      {proto === 'tcp' || proto === 'udp' ? (
        <label>
          {t('Порты (через запятую, можно диапазоны)')}
          <input
            value={portsText}
            onChange={(e) => setPortsText(e.target.value)}
            placeholder="22, 443, 8000-8100"
            required
          />
        </label>
      ) : null}
      <label className="checkbox-label">
        <input
          type="checkbox"
          checked={enabled}
          onChange={(e) => setEnabled(e.target.checked)}
        />
        {t('Включена')}
      </label>
      <div className="form-actions">
        {onCancel ? (
          <button className="btn" type="button" onClick={onCancel}>
            {t('Отмена')}
          </button>
        ) : null}
        <button className="btn btn-primary" type="submit">
          {initial ? t('Сохранить') : t('Создать политику')}
        </button>
      </div>
    </form>
  )
}
