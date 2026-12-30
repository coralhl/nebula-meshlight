import { useEffect, useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { ErrorBox } from '../components/ui'
import { LanguageSwitch, useI18n } from '../i18n'

export default function LoginPage() {
  const { user, login, verify2fa } = useAuth()
  const { t } = useI18n()
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [pendingToken, setPendingToken] = useState<string | null>(null)
  const [code, setCode] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (user) return
    let cancelled = false
    api
      .setupStatus()
      .then((status) => {
        if (!cancelled && status.needs_setup) navigate('/setup', { replace: true })
      })
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [navigate, user])

  if (user) return <Navigate to="/" replace />

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const outcome = await login(username, password)
      if (outcome.mfaRequired && outcome.pendingToken) {
        setPendingToken(outcome.pendingToken)
        setPassword('')
        setCode('')
        return
      }
      navigate('/', { replace: true })
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  async function onVerify(e: FormEvent) {
    e.preventDefault()
    if (!pendingToken) return
    setBusy(true)
    setError(null)
    try {
      await verify2fa(pendingToken, code)
      navigate('/', { replace: true })
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="centered login-page">
      <div className="auth-lang">
        <LanguageSwitch />
      </div>
      {pendingToken ? (
        <form className="card login-card" onSubmit={onVerify}>
          <div className="brand brand-large">
            <img src="/icons/icon-192.png" alt="" className="brand-logo" />
            Nebula Meshlight
          </div>
          <p className="muted">{t('Двухфакторная аутентификация')}</p>
          <ErrorBox error={error} />
          <label>
            {t('Код 2FA или recovery code')}
            <input
              value={code}
              onChange={(e) => setCode(e.target.value)}
              autoFocus
              required
            />
          </label>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {busy ? t('Проверка...') : t('Подтвердить')}
          </button>
          <button
            className="btn"
            type="button"
            onClick={() => {
              setPendingToken(null)
              setCode('')
              setError(null)
            }}
          >
            {t('Назад')}
          </button>
        </form>
      ) : (
        <form className="card login-card" onSubmit={onSubmit}>
          <div className="brand brand-large">
            <img src="/icons/icon-192.png" alt="" className="brand-logo" />
            Nebula Meshlight
          </div>
          <p className="muted">{t('Вход в панель управления')}</p>
          <ErrorBox error={error} />
          <label>
            {t('Логин')}
            <input value={username} onChange={(e) => setUsername(e.target.value)} autoFocus required />
          </label>
          <label>
            {t('Пароль')}
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {busy ? t('Вход...') : t('Войти')}
          </button>
        </form>
      )}
    </div>
  )
}
