import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api'
import { ErrorBox, Loading, formatDate, roleLabel, useAsync } from '../components/ui'
import { LanguageSwitch, useI18n } from '../i18n'

export default function InviteAcceptPage() {
  const { token = '' } = useParams()
  const { t } = useI18n()
  const { data: info, error, loading } = useAsync(
    () => api.invitationInfo(token),
    [token],
  )
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [actionError, setActionError] = useState<unknown>(null)
  const [done, setDone] = useState(false)
  const [busy, setBusy] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setActionError(null)
    try {
      await api.acceptInvitation(token, { username, password })
      setDone(true)
    } catch (err) {
      setActionError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="centered login-page">
      <div className="auth-lang">
        <LanguageSwitch />
      </div>
      <div className="card login-card">
        <div className="brand brand-large">
          <img src="/icons/icon-192.png" alt="" className="brand-logo" />
          Nebula Meshlight
        </div>
        <h2>{t('Принять приглашение')}</h2>
        <ErrorBox error={actionError || error} />
        {loading && !info ? (
          <Loading />
        ) : done ? (
          <>
            <div className="notice-box">{t('Аккаунт создан. Теперь можно войти.')}</div>
            <Link className="btn btn-primary" to="/login">
              {t('На страницу входа')}
            </Link>
          </>
        ) : info ? (
          <>
            <p className="muted">
              {t('Приглашение действительно. Задайте логин и пароль.')}
            </p>
            <p className="small">
              {t('Роль')}: <strong>{roleLabel(info.role, t)}</strong>
              {info.networks.length > 0
                ? ` · ${t('Сети доступа')}: ${info.networks.map((n) => n.name).join(', ')}`
                : ''}
            </p>
            <p className="muted small">
              {t('Действует до')}: {formatDate(info.expires_at)}
            </p>
            <form className="form-stack" onSubmit={onSubmit}>
              <label>
                {t('Логин')}
                <input
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  autoFocus
                  required
                />
              </label>
              <label>
                {t('Пароль (минимум 8 символов)')}
                <input
                  type="password"
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </label>
              <button className="btn btn-primary" type="submit" disabled={busy}>
                {busy ? t('Создать аккаунт') + '...' : t('Создать аккаунт')}
              </button>
            </form>
          </>
        ) : (
          <>
            <p>{t('Приглашение недействительно или уже использовано.')}</p>
            <Link className="btn" to="/login">
              {t('На страницу входа')}
            </Link>
          </>
        )}
      </div>
    </div>
  )
}
