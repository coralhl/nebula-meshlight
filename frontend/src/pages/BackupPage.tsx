import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { StepUpCancelled, useStepUp } from '../stepup'
import { ErrorBox, Loading, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

const COUNT_LABELS: [string, string][] = [
  ['cas', 'CA'],
  ['networks', 'Сети'],
  ['peers', "Peer'ы"],
  ['groups', 'Группы'],
  ['policies', 'Политики'],
  ['routes', 'Exit-узлы'],
  ['dns_records', 'DNS'],
  ['resources', 'Ресурсы'],
  ['resource_groups', 'Группы ресурсов'],
  ['setup_keys', 'Ключи установки'],
  ['users', 'Пользователи'],
  ['invitations', 'Приглашения'],
]

export default function BackupPage() {
  const { t } = useI18n()
  const { logout } = useAuth()
  const { requestStepUp } = useStepUp()
  const navigate = useNavigate()
  const { data, error, loading, reload } = useAsync(() => api.backupStatus(), [])
  const [passphrase, setPassphrase] = useState('')
  const [importPassphrase, setImportPassphrase] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState<'export' | 'import' | null>(null)

  async function onExport(e: FormEvent) {
    e.preventDefault()
    setActionError(null)
    setNotice(null)
    setBusy('export')
    try {
      const stepUpToken = await requestStepUp()
      const blob = await api.exportBackup(passphrase, stepUpToken)
      const url = URL.createObjectURL(blob)
      const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = `nebula-meshlight-backup-${stamp}.nmlbackup`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(url)
      setPassphrase('')
      setNotice(t('Резервная копия скачана'))
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    } finally {
      setBusy(null)
    }
  }

  async function onImport(e: FormEvent) {
    e.preventDefault()
    if (!file) return
    if (!window.confirm(t('Импорт заменит данные инстанса и учётные записи. Продолжить?'))) {
      return
    }
    setActionError(null)
    setNotice(null)
    setBusy('import')
    try {
      const stepUpToken = await requestStepUp()
      await api.importBackup(file, importPassphrase, stepUpToken)
      window.alert(t('Импорт выполнен. Войдите с учётными данными импортированного инстанса.'))
      logout()
      navigate('/login', { replace: true })
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
      setBusy(null)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Резервное копирование')}</h1>
          <p className="muted">{t('Экспорт и импорт зашифрованного инстанса')}</p>
        </div>
        <button className="btn" onClick={() => void reload()}>
          {t('Обновить')}
        </button>
      </div>
      <ErrorBox error={actionError || error} />
      {notice ? <div className="notice-box">{notice}</div> : null}

      <div className="card">
        <h2>{t('Состояние инстанса')}</h2>
        {loading && !data ? (
          <Loading />
        ) : data ? (
          <>
            <p>
              <span className={`badge ${data.can_import ? 'badge-ok' : 'badge-off'}`}>
                {data.can_import
                  ? t('Инстанс пуст — импорт разрешён')
                  : t('Инстанс содержит данные')}
              </span>
            </p>
            <div className="muted small">
              {COUNT_LABELS.map(([key, label]) => `${t(label)}: ${data.counts[key] ?? 0}`).join(' · ')}
            </div>
            {!data.can_import ? (
              <p className="muted small">
                {t("Импорт доступен только в пустой инстанс (один system_admin без CA, сетей и peer'ов).")}
              </p>
            ) : null}
          </>
        ) : null}
      </div>

      <div className="card">
        <h2>{t('Скачать резервную копию')}</h2>
        <form className="form-stack" onSubmit={onExport}>
          <label>
            {t('Парольная фраза для шифрования архива (минимум 8 символов)')}
            <input
              type="password"
              minLength={8}
              maxLength={256}
              value={passphrase}
              onChange={(e) => setPassphrase(e.target.value)}
              required
            />
          </label>
          <p className="muted small">
            {t('Архив содержит расшифрованные ключи CA, TOTP-секреты и настройки внутри AES-256-GCM. Парольная фраза не сохраняется.')}
          </p>
          <div className="form-actions">
            <button className="btn btn-primary" type="submit" disabled={busy !== null}>
              {busy === 'export' ? t('Экспорт...') : t('Скачать резервную копию')}
            </button>
          </div>
        </form>
      </div>

      {data?.can_import ? (
        <div className="card">
          <h2>{t('Импорт резервной копии')}</h2>
          <form className="form-stack" onSubmit={onImport}>
            <label>
              {t('Файл .nmlbackup')}
              <input
                type="file"
                accept=".nmlbackup,application/octet-stream"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                required
              />
            </label>
            <label>
              {t('Парольная фраза')}
              <input
                type="password"
                minLength={8}
                maxLength={256}
                value={importPassphrase}
                onChange={(e) => setImportPassphrase(e.target.value)}
                required
              />
            </label>
            <p className="muted small">
              {t("Импорт заменит текущие учётные записи и настройки данными из архива. После импорта потребуется войти заново.")}
            </p>
            <div className="form-actions">
              <button className="btn btn-danger" type="submit" disabled={busy !== null || !file}>
                {busy === 'import' ? t('Импорт...') : t('Импортировать')}
              </button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  )
}
