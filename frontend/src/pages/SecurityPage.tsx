import { useState, type FormEvent } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { StepUpCancelled, useStepUp } from '../stepup'
import { ErrorBox, Loading, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

export default function SecurityPage() {
  const { t } = useI18n()
  const { refreshUser } = useAuth()
  const { requestStepUp } = useStepUp()
  const { data, error, loading, reload } = useAsync(() => api.twoFactorStatus(), [])
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null)
  const [code, setCode] = useState('')
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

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

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Безопасность')}</h1>
          <p className="muted">{t('Двухфакторная аутентификация и коды восстановления')}</p>
        </div>
      </div>
      <ErrorBox error={actionError || error} />
      {notice ? <div className="notice-box">{notice}</div> : null}

      <div className="card">
        <h2>{t('Двухфакторная аутентификация')}</h2>
        {loading && !data ? (
          <Loading />
        ) : (
          <>
            <p>
              {t('Статус')}:{' '}
              <span className={`badge ${data?.totp_enabled ? 'badge-ok' : 'badge-off'}`}>
                {data?.totp_enabled ? t('2FA включена') : t('2FA отключена')}
              </span>
            </p>
            {data?.totp_enabled ? (
              <>
                <p className="muted small">
                  {t('Осталось кодов восстановления: {count}', {
                    count: data.recovery_codes_remaining,
                  })}
                </p>
                <button
                  className="btn btn-danger"
                  type="button"
                  onClick={() => void onDisable()}
                  disabled={busy}
                >
                  {t('Отключить 2FA')}
                </button>
              </>
            ) : (
              <button
                className="btn btn-primary"
                type="button"
                onClick={() => void startSetup()}
                disabled={busy || Boolean(setup)}
              >
                {t('Настроить 2FA')}
              </button>
            )}
          </>
        )}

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
    </div>
  )
}
