import { useEffect, useState, type FormEvent } from 'react'
import { useNavigate, useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type {
  Group,
  Policy,
  PolicyDestinationType,
  PolicyPreview,
  PolicyPreviewRequest,
  PolicyProto,
  Resource,
  ResourceGroup,
} from '../types'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, Modal, NoNetwork, groupLabel, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

type PolicyFormPayload = NonNullable<PolicyPreviewRequest['policy']>
type PreviewLink = PolicyPreview['added_links'][number]

interface SavePreviewRequest {
  mode: 'create' | 'update'
  policyId: number | null
  payload: PolicyFormPayload
  onSuccess: () => void
}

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

function PolicyImpactView({ preview }: { preview: PolicyPreview }) {
  const { t } = useI18n()
  const navigate = useNavigate()

  function targetText(link: PreviewLink): string {
    return link.target_type === 'resource' ? `${t('Ресурс')}: ${link.target_name}` : link.target_name
  }

  return (
    <div className="field-group" style={{ gap: 14 }}>
      <div>
        <span className="field-label">{t('Источник')}:</span>{' '}
        <span className="badge">{preview.source_label}</span>
        <span className="muted"> → </span>
        <span className="field-label">{t('Назначение')}:</span>{' '}
        <span className="badge">{preview.destination_label}</span>
      </div>

      <div>
        <div className="field-label">
          {t("Затронутые peer'ы ({count})", { count: preview.affected_peers.length })}
        </div>
        {preview.affected_peers.length ? (
          <div style={{ maxHeight: 110, overflowY: 'auto', marginTop: 4 }}>
            {preview.affected_peers.map((peer) => (
              <span key={peer.id} className="badge" title={peer.ip}>
                {peer.name}
              </span>
            ))}
          </div>
        ) : null}
      </div>

      {preview.resources.length ? (
        <div>
          <div className="field-label">{t('Ресурсы')}</div>
          <div style={{ maxHeight: 110, overflowY: 'auto', marginTop: 4 }}>
            {preview.resources.map((resource) => (
              <div key={resource.id}>
                <span className="badge">{resource.name}</span>
                <span className="mono muted">{resource.value}</span>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      <div>
        <span className="badge badge-ok">
          {t('Добавятся связи ({count})', { count: preview.added_links.length })}
        </span>
        {preview.added_links.length ? (
          <>
            <ul style={{ maxHeight: 180, overflowY: 'auto', margin: '8px 0 0', paddingLeft: 20 }}>
              {preview.added_links.slice(0, 200).map((link) => (
                <li key={`${link.source_peer_id}-${link.target_type}-${link.target_id}`}>
                  {link.source_peer_name} → {targetText(link)}
                </li>
              ))}
            </ul>
            {preview.added_links.length > 200 ? (
              <p className="muted small" style={{ margin: '4px 0 0' }}>
                {t('Показаны первые {shown} из {total} связей.', {
                  shown: 200,
                  total: preview.added_links.length,
                })}
              </p>
            ) : null}
          </>
        ) : (
          <div className="muted" style={{ marginTop: 6 }}>
            {t('Нет связей')}
          </div>
        )}
      </div>

      <div>
        <span className="badge badge-off">
          {t('Исчезнут связи ({count})', { count: preview.removed_links.length })}
        </span>
        {preview.removed_links.length ? (
          <>
            <ul style={{ maxHeight: 180, overflowY: 'auto', margin: '8px 0 0', paddingLeft: 20 }}>
              {preview.removed_links.slice(0, 200).map((link) => (
                <li key={`${link.source_peer_id}-${link.target_type}-${link.target_id}`}>
                  {link.source_peer_name} → {targetText(link)}
                </li>
              ))}
            </ul>
            {preview.removed_links.length > 200 ? (
              <p className="muted small" style={{ margin: '4px 0 0' }}>
                {t('Показаны первые {shown} из {total} связей.', {
                  shown: 200,
                  total: preview.removed_links.length,
                })}
              </p>
            ) : null}
          </>
        ) : (
          <div className="muted" style={{ marginTop: 6 }}>
            {t('Нет связей')}
          </div>
        )}
      </div>

      <div className="field-label">
        {t('Всего связей после изменения: {count}', { count: preview.total_links_after })}
      </div>

      <div className="form-actions">
        <button
          type="button"
          className="btn"
          onClick={() => navigate('/map', { state: { policyPreview: preview } })}
        >
          {t('Показать на карте')}
        </button>
      </div>
    </div>
  )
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

  const [saveRequest, setSaveRequest] = useState<SavePreviewRequest | null>(null)
  const [savePreview, setSavePreview] = useState<PolicyPreview | null>(null)
  const [savePreviewError, setSavePreviewError] = useState<unknown>(null)
  const [savePreviewLoading, setSavePreviewLoading] = useState(false)
  const [savePreviewRetry, setSavePreviewRetry] = useState(0)
  const [saving, setSaving] = useState(false)
  const [saveActionError, setSaveActionError] = useState<unknown>(null)

  const [deleting, setDeleting] = useState<Policy | null>(null)
  const [deletePreview, setDeletePreview] = useState<PolicyPreview | null>(null)
  const [deleteError, setDeleteError] = useState<unknown>(null)
  const [deleteLoading, setDeleteLoading] = useState(false)
  const [deleteRetry, setDeleteRetry] = useState(0)
  const [deleteBusy, setDeleteBusy] = useState(false)

  const networkId = network?.id

  useEffect(() => {
    if (!saveRequest || networkId === undefined) return
    let cancelled = false
    setSavePreview(null)
    setSavePreviewError(null)
    setSaveActionError(null)
    setSavePreviewLoading(true)
    api
      .previewPolicy(networkId, {
        mode: saveRequest.mode,
        policy_id: saveRequest.policyId,
        policy: saveRequest.payload,
      })
      .then((result) => {
        if (!cancelled) setSavePreview(result)
      })
      .catch((err: unknown) => {
        if (!cancelled) setSavePreviewError(err)
      })
      .finally(() => {
        if (!cancelled) setSavePreviewLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [networkId, saveRequest, savePreviewRetry])

  useEffect(() => {
    if (!deleting || networkId === undefined) return
    let cancelled = false
    setDeletePreview(null)
    setDeleteError(null)
    setDeleteLoading(true)
    api
      .previewPolicy(networkId, { mode: 'delete', policy_id: deleting.id })
      .then((result) => {
        if (!cancelled) setDeletePreview(result)
      })
      .catch((err: unknown) => {
        if (!cancelled) setDeleteError(err)
      })
      .finally(() => {
        if (!cancelled) setDeleteLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [networkId, deleting, deleteRetry])

  if (!network) return <NoNetwork />

  function requestSavePreview(
    payload: PolicyFormPayload,
    policyId: number | null,
    onSuccess: () => void,
  ) {
    setActionError(null)
    setSaveRequest({
      mode: policyId === null ? 'create' : 'update',
      policyId,
      payload,
      onSuccess,
    })
  }

  function closeSavePreview() {
    if (saving) return
    setSaveRequest(null)
    setSavePreview(null)
    setSavePreviewError(null)
    setSaveActionError(null)
  }

  async function onConfirmSave() {
    if (!network || !saveRequest || !savePreview || saving) return
    setSaving(true)
    setSaveActionError(null)
    try {
      if (saveRequest.mode === 'update' && saveRequest.policyId !== null) {
        await api.updatePolicy(network.id, saveRequest.policyId, saveRequest.payload)
      } else {
        await api.createPolicy(network.id, saveRequest.payload)
      }
      const onSuccess = saveRequest.onSuccess
      setSaveRequest(null)
      setSavePreview(null)
      onSuccess()
    } catch (err) {
      setSaveActionError(err)
    } finally {
      setSaving(false)
    }
  }

  function onDelete(policy: Policy) {
    setActionError(null)
    setDeletePreview(null)
    setDeleteError(null)
    setDeleting(policy)
  }

  function closeDelete() {
    if (deleteBusy) return
    setDeleting(null)
    setDeletePreview(null)
    setDeleteError(null)
  }

  async function onConfirmDelete() {
    if (!network || !deleting || !deletePreview || deleteBusy) return
    setDeleteBusy(true)
    setDeleteError(null)
    try {
      await api.deletePolicy(network.id, deleting.id)
      setDeleting(null)
      setDeletePreview(null)
      await reload()
    } catch (err) {
      setDeleteError(err)
    } finally {
      setDeleteBusy(false)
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
          groups={groups}
          resources={resources}
          resourceGroups={resourceGroups}
          onRequestSave={requestSavePreview}
          onSaved={() => void reload()}
        />
      </details>

      <div className="card">
        <h2>{t('Список политик')}</h2>
        {loading && !data ? (
          <Loading />
        ) : (
          <div className="table-wrap">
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
                    <button className="btn btn-sm btn-danger" onClick={() => onDelete(policy)}>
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
        <Modal
          title={t('Политика {name}', { name: editing.name })}
          onClose={() => {
            if (!saveRequest) setEditing(null)
          }}
          wide
        >
          <PolicyForm
            groups={groups}
            resources={resources}
            resourceGroups={resourceGroups}
            initial={editing}
            onRequestSave={requestSavePreview}
            onCancel={() => {
              if (!saveRequest) setEditing(null)
            }}
            onSaved={() => {
              setEditing(null)
              void reload()
            }}
          />
        </Modal>
      ) : null}

      {saveRequest ? (
        <Modal
          title={t('Подтверждение изменения политики')}
          onClose={closeSavePreview}
          wide
        >
          {savePreviewLoading ? <Loading /> : null}
          <ErrorBox error={savePreviewError || saveActionError} />
          {savePreview ? <PolicyImpactView preview={savePreview} /> : null}
          <div className="form-actions">
            <button type="button" className="btn" onClick={closeSavePreview} disabled={saving}>
              {t('Назад')}
            </button>
            {savePreviewError && !savePreviewLoading ? (
              <button
                type="button"
                className="btn"
                onClick={() => setSavePreviewRetry((value) => value + 1)}
              >
                {t('Повторить')}
              </button>
            ) : null}
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void onConfirmSave()}
              disabled={!savePreview || savePreviewLoading || saving || Boolean(savePreviewError)}
            >
              {saving ? t('Сохранение...') : t('Подтвердить и сохранить')}
            </button>
          </div>
        </Modal>
      ) : null}

      {deleting ? (
        <Modal
          title={t('Удалить политику «{name}»?', { name: deleting.name })}
          onClose={closeDelete}
          wide
        >
          <p className="muted">
            {t('Политика «{name}» будет удалена. Проверьте, какие связи исчезнут.', {
              name: deleting.name,
            })}
          </p>
          {deleteLoading ? <Loading /> : null}
          <ErrorBox error={deleteError} />
          {deletePreview ? <PolicyImpactView preview={deletePreview} /> : null}
          <div className="form-actions">
            <button type="button" className="btn" onClick={closeDelete} disabled={deleteBusy}>
              {t('Отмена')}
            </button>
            {deleteError && !deletePreview && !deleteLoading ? (
              <button
                type="button"
                className="btn"
                onClick={() => setDeleteRetry((value) => value + 1)}
              >
                {t('Повторить')}
              </button>
            ) : null}
            <button
              type="button"
              className="btn btn-danger"
              onClick={() => void onConfirmDelete()}
              disabled={!deletePreview || deleteLoading || deleteBusy}
            >
              {deleteBusy ? t('Удаление...') : t('Подтвердить удаление')}
            </button>
          </div>
        </Modal>
      ) : null}
    </div>
  )
}

function PolicyForm({
  groups,
  resources,
  resourceGroups,
  initial,
  onRequestSave,
  onSaved,
  onCancel,
}: {
  groups: Group[]
  resources: Resource[]
  resourceGroups: ResourceGroup[]
  initial?: Policy
  onRequestSave: (
    payload: PolicyFormPayload,
    policyId: number | null,
    onSuccess: () => void,
  ) => void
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

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    const payload: PolicyFormPayload = {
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
    onRequestSave(payload, initial?.id ?? null, () => {
      if (!initial) {
        setName('')
        setDescription('')
        setSource('')
        setDestGroup('')
        setResourceId('')
        setResourceGroupId('')
        setPortsText(proto === 'icmp' ? '' : proto === 'any' ? 'any' : '')
      }
      onSaved()
    })
  }

  return (
    <form className="form-grid" onSubmit={onSubmit}>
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
