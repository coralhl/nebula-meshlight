import { useState, type FormEvent } from 'react'
import { useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type { Group } from '../types'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, Modal, NoNetwork, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

export default function GroupsPage() {
  const { t } = useI18n()
  const { network } = useOutletContext<LayoutContext>()
  const { data, error, loading, reload } = useAsync(
    async () => (network ? api.listGroups(network.id) : null),
    [network?.id],
  )
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [actionError, setActionError] = useState<unknown>(null)
  const [editing, setEditing] = useState<Group | null>(null)

  if (!network) return <NoNetwork />

  async function onCreate(e: FormEvent) {
    e.preventDefault()
    setActionError(null)
    try {
      await api.createGroup(network!.id, { name, description: description.trim() || null })
      setName('')
      setDescription('')
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  async function onDelete(group: Group) {
    if (!window.confirm(t('Удалить группу «{name}»?', { name: group.name }))) return
    setActionError(null)
    try {
      await api.deleteGroup(network!.id, group.id)
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Группы')}</h1>
          <p className="muted">{t('Группы попадают в сертификаты и используются в политиках и маршрутах')}</p>
        </div>
      </div>
      <ErrorBox error={actionError || error} />

      <details className="card create-details">
        <summary>{t('Создать группу')}</summary>
        
        <form className="form-grid" onSubmit={onCreate}>
          <label>
            {t('Имя')}
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="servers"
              required
            />
          </label>
          <label>
            {t('Описание')}
            <input value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
          <div className="form-actions">
            <button className="btn btn-primary" type="submit">
              {t('Создать')}
            </button>
          </div>
        </form>
      </details>

      <div className="card">
        <h2>{t('Список групп')}</h2>
        {loading && !data ? (
          <Loading />
        ) : (
          <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t('Имя')}</th>
                <th>{t('Описание')}</th>
                <th>{t("Peer'ы")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(data?.items ?? []).map((group) => (
                <tr key={group.id}>
                  <td>
                    <span className="badge">{group.name}</span>
                  </td>
                  <td>{group.description || '—'}</td>
                  <td>{group.peer_count}</td>
                  <td className="actions">
                    <button className="btn btn-sm" onClick={() => setEditing(group)}>
                      {t('Изменить')}
                    </button>
                    <button className="btn btn-sm btn-danger" onClick={() => void onDelete(group)}>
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
        <EditGroupModal
          networkId={network.id}
          group={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            void reload()
          }}
        />
      ) : null}
    </div>
  )
}

function EditGroupModal({
  networkId,
  group,
  onClose,
  onSaved,
}: {
  networkId: number
  group: Group
  onClose: () => void
  onSaved: () => void
}) {
  const { t } = useI18n()
  const [name, setName] = useState(group.name)
  const [description, setDescription] = useState(group.description ?? '')
  const [error, setError] = useState<unknown>(null)

  async function save(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      await api.updateGroup(networkId, group.id, {
        name,
        description: description.trim() || null,
      })
      onSaved()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <Modal title={t('Группа {name}', { name: group.name })} onClose={onClose}>
      <form className="form-stack" onSubmit={save}>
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
