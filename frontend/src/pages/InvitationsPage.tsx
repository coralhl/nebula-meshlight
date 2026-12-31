import { useState, type FormEvent } from 'react'
import { api } from '../api'
import type { Invitation, InvitationSecret, UserRole } from '../types'
import { ErrorBox, Loading, formatDate, roleLabel, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

const ROLES: UserRole[] = ['system_admin', 'network_admin', 'viewer']

function invitationStatus(invitation: Invitation): string {
  if (invitation.used_at) return 'used'
  if (invitation.revoked_at) return 'revoked'
  if (new Date(invitation.expires_at).getTime() <= Date.now()) return 'expired'
  return 'active'
}

export default function InvitationsPage() {
  const { t } = useI18n()
  const { data, error, loading, reload } = useAsync(
    async () => {
      const [invitations, networks] = await Promise.all([
        api.listInvitations(),
        api.listNetworks(),
      ])
      return { invitations, networks: networks.items }
    },
    [],
  )
  const [role, setRole] = useState<UserRole>('viewer')
  const [networkIds, setNetworkIds] = useState<number[]>([])
  const [expiresHours, setExpiresHours] = useState('168')
  const [created, setCreated] = useState<InvitationSecret | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const isSystemAdmin = role === 'system_admin'

  function toggleNetwork(id: number) {
    setNetworkIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    )
  }

  async function onCreate(e: FormEvent) {
    e.preventDefault()
    setActionError(null)
    setNotice(null)
    setBusy(true)
    try {
      const invitation = await api.createInvitation({
        role,
        network_ids: isSystemAdmin ? [] : networkIds,
        expires_in_hours: Number(expiresHours),
      })
      setCreated(invitation)
      setNetworkIds([])
      await reload()
    } catch (err) {
      setActionError(err)
    } finally {
      setBusy(false)
    }
  }

  async function onRevoke(id: number) {
    if (!window.confirm(t('Отозвать приглашение?'))) return
    setActionError(null)
    setNotice(null)
    try {
      await api.revokeInvitation(id)
      setNotice(t('Приглашение отозвано'))
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  async function copyLink() {
    if (!created) return
    const link = `${window.location.origin}/invite/${created.token}`
    try {
      await navigator.clipboard.writeText(link)
      setNotice(t('Ссылка скопирована'))
    } catch {
      setNotice(link)
    }
  }

  function statusLabel(invitation: Invitation): string {
    switch (invitationStatus(invitation)) {
      case 'used':
        return t('Использовано')
      case 'revoked':
        return t('Отозвано')
      case 'expired':
        return t('Просрочено')
      default:
        return t('Активно')
    }
  }

  function networkNames(invitation: Invitation): string {
    if (invitation.role === 'system_admin') return t('Все сети')
    const networks = data?.networks ?? []
    return (
      invitation.network_ids
        .map((id) => networks.find((network) => network.id === id)?.name ?? `#${id}`)
        .join(', ') || '—'
    )
  }

  const link = created ? `${window.location.origin}/invite/${created.token}` : ''

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Приглашения')}</h1>
          <p className="muted">{t('Приглашения с одноразовой ссылкой для новых пользователей')}</p>
        </div>
      </div>
      <ErrorBox error={actionError || error} />
      {notice ? <div className="notice-box">{notice}</div> : null}

      {created ? (
        <div className="card">
          <h2>{t('Ссылка-приглашение')}</h2>
          <p className="muted small">
            {t('Ссылка-приглашение создана. Скопируйте её сейчас: токен показывается один раз.')}
          </p>
          <div style={{ display: 'flex', gap: 8 }}>
            <input readOnly value={link} className="mono" style={{ flex: 1 }} />
            <button className="btn" type="button" onClick={() => void copyLink()}>
              {t('Скопировать')}
            </button>
          </div>
        </div>
      ) : null}

      <details className="card create-details">
        <summary>{t('Создать приглашение')}</summary>
        
        <form className="form-grid" onSubmit={onCreate}>
          <label>
            {t('Роль')}
            <select value={role} onChange={(e) => setRole(e.target.value as UserRole)}>
              {ROLES.map((item) => (
                <option key={item} value={item}>
                  {roleLabel(item, t)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('Срок действия, часов')}
            <input
              type="number"
              min={1}
              max={720}
              value={expiresHours}
              onChange={(e) => setExpiresHours(e.target.value)}
              required
            />
          </label>
          {!isSystemAdmin ? (
            <div>
              <span className="muted small">{t('Сети доступа')}</span>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, marginTop: 6 }}>
                {(data?.networks ?? []).map((network) => (
                  <label className="checkbox-label" key={network.id}>
                    <input
                      type="checkbox"
                      checked={networkIds.includes(network.id)}
                      onChange={() => toggleNetwork(network.id)}
                    />
                    {network.name}
                  </label>
                ))}
              </div>
            </div>
          ) : null}
          <div className="form-actions">
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {t('Создать ссылку-приглашение')}
            </button>
          </div>
        </form>
      </details>

      <div className="card">
        <h2>{t('Приглашения')}</h2>
        {loading && !data ? (
          <Loading />
        ) : (data?.invitations ?? []).length === 0 ? (
          <p className="muted">{t('Нет приглашений')}</p>
        ) : (
          <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t('Роль')}</th>
                <th>{t('Сети доступа')}</th>
                <th>{t('Статус')}</th>
                <th>{t('Создано')}</th>
                <th>{t('Действует до')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(data?.invitations ?? []).map((invitation) => {
                const status = invitationStatus(invitation)
                return (
                  <tr key={invitation.id}>
                    <td>{roleLabel(invitation.role, t)}</td>
                    <td className="small">{networkNames(invitation)}</td>
                    <td>
                      <span className={`badge ${status === 'active' ? 'badge-ok' : 'badge-off'}`}>
                        {statusLabel(invitation)}
                      </span>
                    </td>
                    <td className="small">{formatDate(invitation.created_at)}</td>
                    <td className="small">{formatDate(invitation.expires_at)}</td>
                    <td className="actions">
                      {status === 'active' ? (
                        <button
                          className="btn btn-sm btn-danger"
                          onClick={() => void onRevoke(invitation.id)}
                        >
                          {t('Отозвать')}
                        </button>
                      ) : null}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          </div>
        )}
      </div>
    </div>
  )
}
