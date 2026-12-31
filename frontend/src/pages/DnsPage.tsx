import { useState, type FormEvent } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type { DnsRecord, Peer } from '../types'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, Modal, NoNetwork, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

export default function DnsPage() {
  const { t } = useI18n()
  const { network } = useOutletContext<LayoutContext>()
  const { data, error, loading, reload } = useAsync(
    async () => {
      if (!network) return null
      const [records, peers] = await Promise.all([
        api.listDnsRecords(network.id),
        api.listPeers(network.id),
      ])
      return { records: records.items, peers: peers.items }
    },
    [network?.id],
  )
  const peers: Peer[] = data?.peers ?? []
  const [editing, setEditing] = useState<DnsRecord | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)

  if (!network) return <NoNetwork />

  async function onDelete(record: DnsRecord) {
    if (!window.confirm(t('Удалить DNS-запись «{name}»?', { name: record.name }))) return
    setActionError(null)
    try {
      await api.deleteDnsRecord(network!.id, record.id)
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>DNS</h1>
          <p className="muted">{t('Алиасы и A-записи в домене сети')}</p>
        </div>
      </div>
      <ErrorBox error={actionError || error} />

      {!network.dns_domain ? (
        <div className="warn-box">
          {t('У сети не задан DNS-домен. Задайте его в разделе')}{' '}
          <Link to="/networks">{t('Сети')}</Link>.
        </div>
      ) : (
        <p className="muted">
          {t('Домен сети:')} <span className="mono">{network.dns_domain}</span>.{' '}
          {t("Имена peer'ов резолвятся автоматически как")} &lt;dns_name&gt;.{network.dns_domain}.
        </p>
      )}

      <details className="card create-details">
        <summary>{t('Создать DNS-запись')}</summary>
        
        <DnsForm networkId={network.id} peers={peers} onSaved={() => void reload()} />
      </details>

      <div className="card">
        <h2>{t('Список записей')}</h2>
        {loading && !data ? (
          <Loading />
        ) : (
          <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>FQDN</th>
                <th>{t('Значение')}</th>
                <th>{t('Описание')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(data?.records ?? []).map((record) => (
                <tr key={record.id}>
                  <td className="mono">{record.fqdn}</td>
                  <td className="mono">
                    {record.value ?? peers.find((p) => p.id === record.peer_id)?.ip ?? '—'}
                  </td>
                  <td>{record.description || '—'}</td>
                  <td className="actions">
                    <button className="btn btn-sm" onClick={() => setEditing(record)}>
                      {t('Изменить')}
                    </button>
                    <button className="btn btn-sm btn-danger" onClick={() => void onDelete(record)}>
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
        <Modal title={t('DNS-запись {name}', { name: editing.name })} onClose={() => setEditing(null)}>
          <DnsForm
            networkId={network.id}
            peers={peers}
            initial={editing}
            onCancel={() => setEditing(null)}
            onSaved={() => {
              setEditing(null)
              void reload()
            }}
          />
        </Modal>
      ) : null}
    </div>
  )
}

function DnsForm({
  networkId,
  peers,
  initial,
  onSaved,
  onCancel,
}: {
  networkId: number
  peers: Peer[]
  initial?: DnsRecord
  onSaved: () => void
  onCancel?: () => void
}) {
  const { t } = useI18n()
  const targetMode = initial?.value ? 'value' : 'peer'
  const [name, setName] = useState(initial?.name ?? '')
  const [mode, setMode] = useState<'peer' | 'value'>(targetMode)
  const [peerId, setPeerId] = useState(initial?.peer_id ? String(initial.peer_id) : '')
  const [value, setValue] = useState(initial?.value ?? '')
  const [description, setDescription] = useState(initial?.description ?? '')
  const [error, setError] = useState<unknown>(null)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    const payload = {
      name,
      peer_id: mode === 'peer' ? Number(peerId) : null,
      value: mode === 'value' ? value.trim() : null,
      description: description.trim() || null,
    }
    try {
      if (initial) {
        await api.updateDnsRecord(networkId, initial.id, payload)
      } else {
        await api.createDnsRecord(networkId, payload)
        setName('')
        setPeerId('')
        setValue('')
        setDescription('')
      }
      onSaved()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <form className="form-grid" onSubmit={onSubmit}>
      <ErrorBox error={error} />
      <label>
        {t('Имя (метка)')}
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="db"
          required
        />
      </label>
      <label>
        {t('Указывает на')}
        <select value={mode} onChange={(e) => setMode(e.target.value as 'peer' | 'value')}>
          <option value="peer">peer</option>
          <option value="value">{t('IP-адрес')}</option>
        </select>
      </label>
      {mode === 'peer' ? (
        <label>
          Peer
          <select value={peerId} onChange={(e) => setPeerId(e.target.value)} required>
            <option value="">{t('— выберите peer —')}</option>
            {peers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.ip})
              </option>
            ))}
          </select>
        </label>
      ) : (
        <label>
          IPv4
          <input
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder="192.168.10.20"
            required
          />
        </label>
      )}
      <label>
        {t('Описание')}
        <input value={description} onChange={(e) => setDescription(e.target.value)} />
      </label>
      <div className="form-actions">
        {onCancel ? (
          <button className="btn" type="button" onClick={onCancel}>
            {t('Отмена')}
          </button>
        ) : null}
        <button className="btn btn-primary" type="submit">
          {initial ? t('Сохранить') : t('Создать запись')}
        </button>
      </div>
    </form>
  )
}
