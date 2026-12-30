import { useEffect, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { useI18n } from '../i18n'
import { api } from '../api'
import { useAuth } from '../auth'
import type { SystemSettings } from '../types'
import { ErrorBox, Loading, formatDate, useAsync } from '../components/ui'
import { StepUpCancelled, useStepUp } from '../stepup'

function SourceBadge({ source }: { source: 'env' | 'settings' }) {
  const { t } = useI18n()
  return (
    <span className={`badge ${source === 'settings' ? 'badge-ok' : 'badge-off'}`}>
      {t('источник:')} {source === 'settings' ? t('настройки') : '.env'}
    </span>
  )
}

export default function SettingsPage() {
  const { t } = useI18n()
  const { logout } = useAuth()
  const navigate = useNavigate()
  const { requestStepUp } = useStepUp()
  const { data, error, loading, reload } = useAsync<SystemSettings | null>(
    () => api.getSettings(),
    [],
  )
  const [externalUrl, setExternalUrl] = useState('')
  const [setupKeyTtl, setSetupKeyTtl] = useState('24')
  const [pollInterval, setPollInterval] = useState('15')
  const [certValidDays, setCertValidDays] = useState('365')
  const [accessTokenMinutes, setAccessTokenMinutes] = useState('60')
  const [nebulaBin, setNebulaBin] = useState('')
  const [nebulaCertBin, setNebulaCertBin] = useState('')
  const [secretKey, setSecretKey] = useState('')
  const [actionError, setActionError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!data) return
    setExternalUrl(data.external_url ?? '')
    setSetupKeyTtl(String(data.default_setup_key_ttl_hours))
    setPollInterval(String(data.agent_poll_interval_seconds))
    setCertValidDays(String(data.peer_cert_valid_days))
    setAccessTokenMinutes(String(data.access_token_expire_minutes))
    setNebulaBin(data.nebula_bin)
    setNebulaCertBin(data.nebula_cert_bin)
  }, [data])

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setActionError(null)
    setNotice(null)
    setBusy(true)
    try {
      const secretChanged = secretKey.trim().length > 0
      let stepUpToken: string | undefined
      if (secretChanged) {
        try {
          stepUpToken = await requestStepUp()
        } catch (err) {
          if (err instanceof StepUpCancelled) return
          throw err
        }
      }
      await api.updateSettings(
        {
          external_url: externalUrl.trim() || null,
          default_setup_key_ttl_hours: Number(setupKeyTtl),
          agent_poll_interval_seconds: Number(pollInterval),
          peer_cert_valid_days: Number(certValidDays),
          access_token_expire_minutes: Number(accessTokenMinutes),
          nebula_bin: nebulaBin.trim() || null,
          nebula_cert_bin: nebulaCertBin.trim() || null,
          ...(secretChanged ? { secret_key: secretKey.trim() } : {}),
        },
        stepUpToken,
      )
      if (secretChanged) {
        window.alert(t('SECRET_KEY изменён. Все текущие сессии завершены, войдите заново.'))
        logout()
        navigate('/login', { replace: true })
        return
      }
      setSecretKey('')
      setNotice(t('Настройки сохранены'))
      await reload()
    } catch (err) {
      setActionError(err)
    } finally {
      setBusy(false)
    }
  }

  async function resetToEnv() {
    if (!window.confirm(
      t('Вернуть SECRET_KEY, время жизни токена и пути Nebula к значениям из .env?'),
    )) {
      return
    }
    setActionError(null)
    setNotice(null)
    const secretWasFromSettings = data?.secret_key_source === 'settings'
    try {
      let stepUpToken: string | undefined
      if (secretWasFromSettings) {
        try {
          stepUpToken = await requestStepUp()
        } catch (err) {
          if (err instanceof StepUpCancelled) return
          throw err
        }
      }
      await api.updateSettings(
        {
          secret_key: null,
          access_token_expire_minutes: null,
          nebula_bin: null,
          nebula_cert_bin: null,
        },
        stepUpToken,
      )
      if (secretWasFromSettings) {
        window.alert(t('SECRET_KEY возвращён к значению из .env. Войдите заново.'))
        logout()
        navigate('/login', { replace: true })
        return
      }
      setSecretKey('')
      setNotice(t('Значения из .env восстановлены'))
      await reload()
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    }
  }

  const dirty = Boolean(data) && (
    externalUrl !== (data?.external_url ?? '') ||
    setupKeyTtl !== String(data?.default_setup_key_ttl_hours) ||
    pollInterval !== String(data?.agent_poll_interval_seconds) ||
    certValidDays !== String(data?.peer_cert_valid_days) ||
    accessTokenMinutes !== String(data?.access_token_expire_minutes) ||
    nebulaBin !== (data?.nebula_bin ?? '') ||
    nebulaCertBin !== (data?.nebula_cert_bin ?? '') ||
    secretKey.trim().length > 0
  )

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Системные настройки')}</h1>
          <p className="muted">{t('Параметры control plane, секреты и пути к бинарникам')}</p>
        </div>
      </div>
      <ErrorBox error={actionError || error} />
      {notice ? <div className="notice-box">{notice}</div> : null}

      {loading && !data ? (
        <Loading />
      ) : (
        <form className="settings-form" onSubmit={onSubmit}>
          <div className="settings-grid">
            <section className="card form-stack">
              <h2>{t('Общие')}</h2>
              <label>
                {t('Внешний URL control plane')}
                <input
                  value={externalUrl}
                  onChange={(e) => setExternalUrl(e.target.value)}
                  placeholder={window.location.origin}
                />
                <span className="field-hint">
                  {t('Подставляется в команду enroll на странице «Ключи установки». Пусто — используется текущий адрес из браузера.')}
                </span>
              </label>
              <label>
                {t('Срок setup key по умолчанию, часов')}
                <input
                  type="number"
                  min={1}
                  max={720}
                  value={setupKeyTtl}
                  onChange={(e) => setSetupKeyTtl(e.target.value)}
                  required
                />
              </label>
              <label>
                {t('Интервал опроса агента, секунд')}
                <input
                  type="number"
                  min={1}
                  max={3600}
                  value={pollInterval}
                  onChange={(e) => setPollInterval(e.target.value)}
                  required
                />
              </label>
              <label>
                {t("Срок сертификата peer'а по умолчанию, дней")}
                <input
                  type="number"
                  min={1}
                  max={3650}
                  value={certValidDays}
                  onChange={(e) => setCertValidDays(e.target.value)}
                  required
                />
              </label>
            </section>

            <section className="card form-stack">
              <h2>{t('Секреты и окружение')}</h2>
              <label>
                <span>
                  SECRET_KEY <SourceBadge source={data?.secret_key_source ?? 'env'} />
                </span>
                <input
                  type="password"
                  value={secretKey}
                  onChange={(e) => setSecretKey(e.target.value)}
                  placeholder={
                    data?.secret_key_source === 'settings'
                      ? t('Новое значение (пусто — не менять)')
                      : t('Не задан в настройках, используется .env (минимум 32 байта)')
                  }
                  minLength={32}
                />
                <span className="field-hint">
                  {t('Хранится в БД в зашифрованном виде. Смена SECRET_KEY завершит текущие сессии.')}
                </span>
              </label>
              <label>
                <span>
                  ACCESS_TOKEN_EXPIRE_MINUTES{' '}
                  <SourceBadge source={data?.access_token_expire_minutes_source ?? 'env'} />
                </span>
                <input
                  type="number"
                  min={1}
                  max={525600}
                  value={accessTokenMinutes}
                  onChange={(e) => setAccessTokenMinutes(e.target.value)}
                  required
                />
              </label>
              <label>
                <span>
                  NEBULA_BIN <SourceBadge source={data?.nebula_bin_source ?? 'env'} />
                </span>
                <input value={nebulaBin} onChange={(e) => setNebulaBin(e.target.value)} />
                <span className="field-hint">
                  {t('Путь к бинарнику nebula на control plane (для проверки/запуска).')}
                </span>
              </label>
              <label>
                <span>
                  NEBULA_CERT_BIN <SourceBadge source={data?.nebula_cert_bin_source ?? 'env'} />
                </span>
                <input value={nebulaCertBin} onChange={(e) => setNebulaCertBin(e.target.value)} />
                <span className="field-hint">
                  {t("Путь к nebula-cert для выпуска CA и сертификатов peer'ов.")}
                </span>
              </label>
            </section>
          </div>

          <div className="card settings-save-bar">
            <div className="settings-save-meta">
              {dirty ? (
                <span className="badge badge-warn">{t('Есть несохранённые изменения')}</span>
              ) : null}
              {data ? (
                <span className="muted small">
                  {t('Последнее изменение: {date}', { date: formatDate(data.updated_at) })}
                </span>
              ) : null}
            </div>
            <div className="form-actions" style={{ margin: 0 }}>
              <button className="btn" type="button" onClick={() => void resetToEnv()}>
                {t('Вернуть значения из .env')}
              </button>
              <button className="btn btn-primary" type="submit" disabled={busy}>
                {busy ? t('Сохранение...') : t('Сохранить настройки')}
              </button>
            </div>
          </div>
        </form>
      )}

      <div className="card">
        <h2>{t('Только .env (bootstrap)')}</h2>
        <p className="muted">
          {t('Эти параметры нужны до подключения к БД или для расшифровки секретов и задаются только в')}{' '}
          <span className="mono">.env</span>:{' '}
          <span className="mono">DATABASE_URL</span>,{' '}
          <span className="mono">NEBULA_MASTER_KEY</span>,{' '}
          <span className="mono">SQL_ECHO</span>.
        </p>
      </div>
    </div>
  )
}
