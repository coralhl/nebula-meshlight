import { useState, type FormEvent } from 'react'
import { api } from '../api'
import { useI18n } from '../i18n'
import { ErrorBox, Loading, formatDate, useAsync } from '../components/ui'
import { StepUpCancelled, useStepUp } from '../stepup'

export default function CasPage() {
  const { t } = useI18n()
  const { requestStepUp } = useStepUp()
  const { data, error, loading, reload } = useAsync(() => api.listCas(), [])
  const [name, setName] = useState('')
  const [validDays, setValidDays] = useState('3650')
  const [actionError, setActionError] = useState<unknown>(null)

  async function onCreate(e: FormEvent) {
    e.preventDefault()
    setActionError(null)
    try {
      await api.createCa({ name, valid_days: Number(validDays) })
      setName('')
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  async function onDelete(id: number, caName: string) {
    if (!window.confirm(t('Удалить CA «{name}»?', { name: caName }))) return
    setActionError(null)
    try {
      const stepUpToken = await requestStepUp()
      await api.deleteCa(id, stepUpToken)
      await reload()
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Центры сертификации (CA)')}</h1>
          <p className="muted">{t('Ключи CA хранятся зашифрованными и не показываются')}</p>
        </div>
      </div>
      <ErrorBox error={actionError || error} />

      <details className="card create-details">
        <summary>{t('Создать CA')}</summary>
        
        <form className="form-grid" onSubmit={onCreate}>
          <label>
            {t('Имя')}
            <input value={name} onChange={(e) => setName(e.target.value)} required />
          </label>
          <label>
            {t('Срок действия, дней')}
            <input
              type="number"
              min={1}
              max={36500}
              value={validDays}
              onChange={(e) => setValidDays(e.target.value)}
              required
            />
          </label>
          <div className="form-actions">
            <button className="btn btn-primary" type="submit">
              {t('Создать CA')}
            </button>
          </div>
        </form>
      </details>

      <div className="card">
        <h2>{t('Список CA')}</h2>
        {loading && !data ? (
          <Loading />
        ) : (
          <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t('Имя')}</th>
                <th>Fingerprint</th>
                <th>{t('Действует до')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(data?.items ?? []).map((ca) => (
                <tr key={ca.id}>
                  <td>{ca.name}</td>
                  <td className="mono small">{ca.fingerprint}</td>
                  <td>{formatDate(ca.valid_until)}</td>
                  <td className="actions">
                    <button
                      className="btn btn-sm btn-danger"
                      onClick={() => void onDelete(ca.id, ca.name)}
                    >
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
    </div>
  )
}
