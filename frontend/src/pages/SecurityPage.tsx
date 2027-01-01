import { useState, type FormEvent } from 'react'
import { api } from '../api'
import type { ApiTokenSecret } from '../types'
import { useAuth } from '../auth'
import { StepUpCancelled, useStepUp } from '../stepup'
import { ErrorBox, Loading, formatDate, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

function formatShortDateTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(date.getDate())}.${pad(date.getMonth() + 1)}.${String(date.getFullYear()).slice(-2)} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export default function SecurityPage() {
  const { t } = useI18n()
  const { refreshUser } = useAuth()
  const { requestStepUp } = useStepUp()
  const { data, error, loading, reload } = useAsync(() => api.twoFactorStatus(), [])
  const {
    data: tokens,
    error: tokensError,
    reload: reloadTokens,
  } = useAsync(() => api.listApiTokens(), [])
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null)
  const [code, setCode] = useState('')
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [tokenName, setTokenName] = useState('')
  const [tokenDays, setTokenDays] = useState('90')
  const [createdToken, setCreatedToken] = useState<ApiTokenSecret | null>(null)
  const [tokenStatus, setTokenStatus] = useState<string | null>(null)

  async function startSetup() {
    setActionError(null)
    setNotice(null)
    setBusy(true)
    try {
      const result = await api.setupTwoFactor()
      setSetup(result)
      setCode('')
      setRecoveryCodes(null)
    } catch (err) {
      setActionError(err)
    } finally {
      setBusy(false)
    }
  }

  async function onEnable(e: FormEvent) {
    e.preventDefault()
    setActionError(null)
    setNotice(null)
    setBusy(true)
    try {
      const result = await api.enableTwoFactor(code)
      setRecoveryCodes(result.recovery_codes)
      setSetup(null)
      setCode('')
      await reload()
      await refreshUser()
      setNotice(t('2FA включена'))
    } catch (err) {
      setActionError(err)
    } finally {
      setBusy(false)
    }
  }

  async function onDisable() {
    if (!window.confirm(t('Отключить двухфакторную аутентификацию?'))) return
    setActionError(null)
    setNotice(null)
    setBusy(true)
    try {
      const token = await requestStepUp()
      await api.disableTwoFactor(token)
      setRecoveryCodes(null)
      setSetup(null)
      await reload()
      await refreshUser()
      setNotice(t('2FA отключена'))
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    } finally {
      setBusy(false)
    }
  }

  async function onCreateToken(e: FormEvent) {
    e.preventDefault()
    setActionError(null)
    setNotice(null)
    setTokenStatus(null)
    setBusy(true)
    try {
      const stepUpToken = await requestStepUp()
      const result = await api.createApiToken(
        { name: tokenName, expires_in_days: Number(tokenDays) },
        stepUpToken,
      )
      setCreatedToken(result)
      setTokenName('')
      await reloadTokens()
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    } finally {
      setBusy(false)
    }
  }

  async function onRevokeToken(id: number, name: string) {
    if (!window.confirm(t('Отозвать API-токен «{name}»?', { name }))) return
    setActionError(null)
    setNotice(null)
    setTokenStatus(null)
    setBusy(true)
    try {
      const stepUpToken = await requestStepUp()
      await api.revokeApiToken(id, stepUpToken)
      setTokenStatus(t('API-токен {name} отозван', { name }))
      await reloadTokens()
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    } finally {
      setBusy(false)
    }
  }

  async function onDeleteToken(id: number, name: string) {
    if (!window.confirm(t('Удалить API-токен «{name}» навсегда?', { name }))) return
    setActionError(null)
    setNotice(null)
    setTokenStatus(null)
    setBusy(true)
    try {
      const stepUpToken = await requestStepUp()
      await api.deleteApiToken(id, stepUpToken)
      setTokenStatus(t('API-токен {name} удалён', { name }))
      await reloadTokens()
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    } finally {
      setBusy(false)
    }
  }

  async function copyToken() {
    if (!createdToken) return
    try {
      await navigator.clipboard.writeText(createdToken.token)
      setTokenStatus(t('Токен скопирован'))
    } catch {
      setTokenStatus(createdToken.token)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Безопасность')}</h1>
          <p className="muted">{t('Двухфакторная аутентификация и коды восстановления')}</p>
        </div>
      </div>
      <ErrorBox error={actionError || error || tokensError} />
      {notice ? <div className="notice-box">{notice}</div> : null}

      <div className="card form-stack">
        <div className="modal-toolbar" style={{ marginBottom: 0, alignItems: 'flex-start' }}>
          <div>
            <h2 style={{ margin: 0 }}>{t('Двухфакторная аутентификация')}</h2>
            <span
              className={`badge ${data?.totp_enabled ? 'badge-ok' : 'badge-off'}`}
              style={{ marginTop: 8 }}
            >
              {data?.totp_enabled ? t('2FA включена') : t('2FA отключена')}
            </span>
          </div>
          {data?.totp_enabled ? (
            <button
              className="btn btn-danger btn-sm"
              type="button"
              onClick={() => void onDisable()}
              disabled={busy}
            >
              {t('Отключить 2FA')}
            </button>
          ) : (
            <button
              className="btn btn-primary btn-sm"
              type="button"
              onClick={() => void startSetup()}
              disabled={busy || Boolean(setup)}
            >
              {t('Настроить 2FA')}
            </button>
          )}
        </div>
        {loading && !data ? (
          <Loading />
        ) : data?.totp_enabled ? (
          <p className="muted small" style={{ margin: 0 }}>
            {t('Осталось кодов восстановления: {count}', {
              count: data.recovery_codes_remaining,
            })}
          </p>
        ) : null}

        {setup ? (
          <div style={{ marginTop: 18 }}>
            <h3>{t('Подключите приложение-аутентификатор')}</h3>
            <p className="muted small">
              {t('Секрет для приложения-аутентификатора')}:
            </p>
            <p className="mono break-all">{setup.secret}</p>
            <p className="muted small">{t('Ссылка otpauth')}:</p>
            <p className="mono small break-all">{setup.otpauth_uri}</p>
            <form className="form-stack" onSubmit={onEnable}>
              <label>
                {t('Введите код из приложения')}
                <input
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  required
                />
              </label>
              <div className="form-actions">
                <button
                  className="btn"
                  type="button"
                  onClick={() => {
                    setSetup(null)
                    setCode('')
                  }}
                >
                  {t('Отмена')}
                </button>
                <button className="btn btn-primary" type="submit" disabled={busy}>
                  {t('Подтвердить и включить')}
                </button>
              </div>
            </form>
          </div>
        ) : null}

        {recoveryCodes ? (
          <div className="warn-box" style={{ marginTop: 18 }}>
            <strong>{t('Коды восстановления')}</strong>
            <p className="small">
              {t('Сохраните коды восстановления в надёжном месте. Они показываются один раз.')}
            </p>
            <div
              className="mono"
              style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 4 }}
            >
              {recoveryCodes.map((item) => (
                <span key={item}>{item}</span>
              ))}
            </div>
          </div>
        ) : null}
      </div>

      <div className="card form-stack">
        <div>
          <h2 style={{ marginBottom: 4 }}>{t('API-токены')}</h2>
          <p className="muted small" style={{ margin: 0 }}>
            {t('Долгоживущие токены для MCP-сервера и автоматизации. Токен наследует вашу роль и доступные сети; токен показывается один раз.')}
          </p>
        </div>
        {tokenStatus ? <div className="notice-box">{tokenStatus}</div> : null}
        {createdToken ? (
          <div className="warn-box">
            <strong>{t('Новый API-токен создан. Скопируйте его сейчас:')}</strong>
            <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
              <input readOnly className="mono" style={{ flex: 1 }} value={createdToken.token} />
              <button className="btn" type="button" onClick={() => void copyToken()}>
                {t('Скопировать')}
              </button>
            </div>
          </div>
        ) : null}
        <form className="form-grid" onSubmit={onCreateToken} style={{ justifyContent: 'flex-start' }}>
          <label>
            {t('Название токена')}
            <input
              value={tokenName}
              onChange={(e) => setTokenName(e.target.value)}
              placeholder="mcp-laptop"
              maxLength={64}
              required
            />
          </label>
          <label>
            {t('Срок действия, дней')}
            <input
              type="number"
              min={1}
              max={3650}
              value={tokenDays}
              onChange={(e) => setTokenDays(e.target.value)}
              required
            />
          </label>
          <div className="form-actions" style={{ justifyContent: 'flex-start' }}>
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {t('Создать токен')}
            </button>
          </div>
        </form>
        {tokens && tokens.length > 0 ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t('Название')}</th>
                  <th>{t('Создан')}</th>
                  <th>{t('Действует до')}</th>
                  <th>{t('Последнее использование')}</th>
                  <th>{t('Статус')}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {tokens.map((token) => (
                  <tr key={token.id}>
                    <td>{token.name}</td>
                    <td className="small nowrap" title={formatDate(token.created_at)}>
                      {formatShortDateTime(token.created_at)}
                    </td>
                    <td className="small nowrap" title={formatDate(token.expires_at)}>
                      {formatShortDateTime(token.expires_at)}
                    </td>
                    <td
                      className="small nowrap"
                      title={token.last_used_at ? formatDate(token.last_used_at) : undefined}
                    >
                      {token.last_used_at ? formatShortDateTime(token.last_used_at) : '—'}
                    </td>
                    <td>
                      <span className={`badge ${token.revoked_at ? 'badge-off' : 'badge-ok'}`}>
                        {token.revoked_at ? t('Отозван') : t('Активен')}
                      </span>
                    </td>
                    <td className="actions">
                      {!token.revoked_at ? (
                        <button
                          className="btn btn-sm btn-danger"
                          type="button"
                          onClick={() => void onRevokeToken(token.id, token.name)}
                          disabled={busy}
                        >
                          {t('Отозвать')}
                        </button>
                      ) : (
                        <button
                          className="btn btn-sm btn-danger"
                          type="button"
                          onClick={() => void onDeleteToken(token.id, token.name)}
                          disabled={busy}
                        >
                          {t('Удалить навсегда')}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted">{t('API-токенов пока нет.')}</p>
        )}
      </div>
    </div>
  )
}
