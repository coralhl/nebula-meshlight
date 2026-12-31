import { Link } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { api } from '../api'
import type { Network, User, UserRole } from '../types'
import { ErrorBox, Loading, roleLabel, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

const ROLES: UserRole[] = ['system_admin', 'network_admin', 'viewer']

function UserRow({
  user,
  networks,
  onChanged,
}: {
  user: User
  networks: Network[]
  onChanged: () => Promise<void>
}) {
  const { t } = useI18n()
  const [role, setRole] = useState<UserRole>(user.role)
  const [networkIds, setNetworkIds] = useState<number[]>(user.network_ids)
  const [error, setError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    setRole(user.role)
    setNetworkIds(user.network_ids)
  }, [user])

  const isSystemAdmin = role === 'system_admin'

  function toggleNetwork(id: number) {
    setNetworkIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    )
  }

  async function onSave() {
    setError(null)
    setNotice(null)
    setBusy(true)
    try {
      await api.updateUser(user.id, {
        role,
        network_ids: isSystemAdmin ? [] : networkIds,
      })
      setNotice(t('Пользователь {name} обновлён', { name: user.username }))
      await onChanged()
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  async function onDelete() {
    if (!window.confirm(t('Удалить пользователя «{name}»?', { name: user.username }))) {
      return
    }
    setError(null)
    setNotice(null)
    setBusy(true)
    try {
      await api.deleteUser(user.id)
      await onChanged()
    } catch (err) {
      setError(err)
      setBusy(false)
    }
  }

  return (
    <tr>
      <td>
        <strong>{user.username}</strong>
      </td>
      <td>
        <select
          aria-label={t('Роль')}
          value={role}
          onChange={(e) => setRole(e.target.value as UserRole)}
        >
          {ROLES.map((item) => (
            <option key={item} value={item}>
              {roleLabel(item, t)}
            </option>
          ))}
        </select>
        <ErrorBox error={error} />
        {notice ? <div className="muted small">{notice}</div> : null}
      </td>
      <td>
        {isSystemAdmin ? (
          <span className="muted small">{t('Все сети')}</span>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            {networks.length === 0 ? (
              <span className="muted small">—</span>
            ) : (
              networks.map((network) => (
                <label className="checkbox-label" key={network.id}>
                  <input
                    type="checkbox"
                    checked={networkIds.includes(network.id)}
                    onChange={() => toggleNetwork(network.id)}
                  />
                  {network.name}
                </label>
              ))
            )}
          </div>
        )}
      </td>
      <td className="actions">
        <button className="btn btn-sm btn-primary" onClick={() => void onSave()} disabled={busy}>
          {t('Сохранить')}
        </button>
        <button className="btn btn-sm btn-danger" onClick={() => void onDelete()} disabled={busy}>
          {t('Удалить')}
        </button>
      </td>
    </tr>
  )
}

export default function UsersPage() {
  const { t } = useI18n()
  const { data, error, loading, reload } = useAsync(
    async () => {
      const [users, networks] = await Promise.all([
        api.listUsers(),
        api.listNetworks(),
      ])
      return { users, networks: networks.items }
    },
    [],
  )

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Пользователи')}</h1>
          <p className="muted">{t('Пользователи control plane и роли доступа')}</p>
        </div>
        <Link className="btn btn-primary" to="/invitations">
          {t('Пригласить пользователя')}
        </Link>
      </div>
      <ErrorBox error={error} />
      <div className="card">
        {loading && !data ? (
          <Loading />
        ) : (
          <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t('Логин')}</th>
                <th>{t('Роль')}</th>
                <th>{t('Сети доступа')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(data?.users ?? []).map((user) => (
                <UserRow
                  key={user.id}
                  user={user}
                  networks={data?.networks ?? []}
                  onChanged={reload}
                />
              ))}
            </tbody>
          </table>
          </div>
        )}
      </div>
    </div>
  )
}
