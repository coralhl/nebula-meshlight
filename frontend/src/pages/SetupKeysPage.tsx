import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type { Group, SetupKey, SetupKeySecret } from '../types'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, Modal, NoNetwork, formatDate, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

type SetupKeyState = 'active' | 'revoked' | 'expired' | 'exhausted'

function setupKeyState(key: SetupKey): SetupKeyState {
  if (key.revoked_at) return 'revoked'
  if (new Date(key.expires_at).getTime() <= Date.now()) return 'expired'
  const exhausted = key.reusable
    ? key.max_uses !== null && key.uses >= key.max_uses
    : key.uses >= 1
  return exhausted ? 'exhausted' : 'active'
}

function setupKeyStatusLabel(state: SetupKeyState, t: (key: string) => string): string {
  switch (state) {
    case 'active':
      return t('активен')
    case 'revoked':
      return t('Отозван')
    case 'expired':
      return t('истёк')
    case 'exhausted':
      return t('использован')
  }
}

function setupKeyStatusTone(state: SetupKeyState): string {
  if (state === 'active') return 'ok'
  if (state === 'expired') return 'warn'
  return 'off'
}

export default function SetupKeysPage() {
  const { network } = useOutletContext<LayoutContext>()
  const { t } = useI18n()
  const { data, error, loading, reload } = useAsync(
    async () => {
      if (!network) return null
      const [keys, groups, settings] = await Promise.all([
        api.listSetupKeys(network.id),
        api.listGroups(network.id),
        api.getSettings(),
      ])
      return { keys: keys.items, groups: groups.items, settings }
    },
    [network?.id],
  )
  const groups: Group[] = data?.groups ?? []

  const [name, setName] = useState('')
  const [peerName, setPeerName] = useState('')
  const [defaultGroup, setDefaultGroup] = useState<string>('')
  const [reusable, setReusable] = useState(false)
  const [maxUses, setMaxUses] = useState('')
  const [expiresAt, setExpiresAt] = useState('')
  const [actionError, setActionError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [createdKey, setCreatedKey] = useState<{
    keyData: SetupKeySecret
    peerName: string
  } | null>(null)

  if (!network) return <NoNetwork />

  async function onCreate(e: FormEvent) {
    e.preventDefault()
    setActionError(null)
    try {
      const key = await api.createSetupKey(network!.id, {
        name,
        default_group_id: defaultGroup ? Number(defaultGroup) : null,
        reusable,
        max_uses: reusable && maxUses ? Number(maxUses) : null,
        expires_at: expiresAt ? new Date(expiresAt).toISOString() : null,
      })
      setCreatedKey({ keyData: key, peerName: peerName.trim() })
      setName('')
      setPeerName('')
      setDefaultGroup('')
      setReusable(false)
      setMaxUses('')
      setExpiresAt('')
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  async function onRevoke(keyId: number, keyName: string) {
    if (!window.confirm(t('Отозвать setup key «{name}»?', { name: keyName }))) return
    setActionError(null)
    setNotice(null)
    try {
      await api.revokeSetupKey(network!.id, keyId)
      setNotice(t('Setup key {name} отозван', { name: keyName }))
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  async function onPurge(keyId: number, keyName: string) {
    if (!window.confirm(t('Удалить отозванный setup key «{name}» навсегда?', { name: keyName }))) return
    setActionError(null)
    setNotice(null)
    try {
      await api.purgeSetupKey(network!.id, keyId)
      setNotice(t('Setup key {name} удалён', { name: keyName }))
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  async function onRemoveInactive(key: SetupKey) {
    if (!window.confirm(t('Удалить неактивный setup key «{name}»?', { name: key.name }))) return
    setActionError(null)
    setNotice(null)
    try {
      await api.revokeSetupKey(network!.id, key.id)
      await api.purgeSetupKey(network!.id, key.id)
      setNotice(t('Setup key {name} удалён', { name: key.name }))
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  async function onPurgeAll() {
    const revokedCount = (data?.keys ?? []).filter((k) => k.revoked_at).length
    if (revokedCount === 0) return
    if (
      !window.confirm(
        t('Удалить все отозванные setup keys ({count}) навсегда?', { count: revokedCount }),
      )
    )
      return
    setActionError(null)
    setNotice(null)
    try {
      const result = await api.purgeRevokedSetupKeys(network!.id)
      setNotice(t('Удалено отозванных ключей: {count}', { count: result.deleted }))
      await reload()
    } catch (err) {
      setActionError(err)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Ключи установки')}</h1>
          <p className="muted">{t('Ключи для первичной привязки агентов')}</p>
        </div>
      </div>
      <ErrorBox error={actionError || error} />
      {notice ? <div className="notice-box">{notice}</div> : null}

      <div className="card">
        <h2>{t('Создать setup key')}</h2>
        <form className="form-grid form-grid-dense" onSubmit={onCreate}>
          <label>
            {t('Название ключа')}
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="laptops-2026"
              required
            />
            <span className="field-hint">{t('Видно только в списке ключей')}</span>
          </label>
          <label title={t("Имя подключаемого peer'а")}>
            {t("Имя peer'а")}
            <input
              value={peerName}
              onChange={(e) => setPeerName(e.target.value)}
              placeholder="laptop-1"
            />
            <span className="field-hint">{t('Подставится в команду enroll и на страницу установки')}</span>
          </label>
          <label title={t('Группа по умолчанию')}>
            {t('Группа')}
            <select value={defaultGroup} onChange={(e) => setDefaultGroup(e.target.value)}>
              <option value="">{t('Без группы')}</option>
              {groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </select>
          </label>
          <label className="checkbox-label form-checkbox">
            <input
              type="checkbox"
              checked={reusable}
              onChange={(e) => setReusable(e.target.checked)}
            />
            {t('Многоразовый')}
          </label>
          {reusable ? (
            <label title={t('Максимум использований (пусто = без лимита)')}>
              {t('Максимум использований')}
              <input
                type="number"
                min={1}
                value={maxUses}
                onChange={(e) => setMaxUses(e.target.value)}
              />
              <span className="field-hint">{t('Пусто — без лимита')}</span>
            </label>
          ) : null}
          <label title={t('Действует до (пусто = 24 часа)')}>
            {t('Действует до')}
            <input
              type="datetime-local"
              value={expiresAt}
              onChange={(e) => setExpiresAt(e.target.value)}
            />
            <span className="field-hint">{t('Пусто — 24 часа')}</span>
          </label>
          <div className="form-actions">
            <button className="btn btn-primary" type="submit">
              {t('Создать ключ')}
            </button>
          </div>
        </form>
      </div>

      <div className="card">
        <div className="modal-toolbar">
          <h2>{t('Ключи')}</h2>
          {(data?.keys ?? []).some((k) => k.revoked_at) ? (
            <button className="btn btn-sm btn-danger" onClick={() => void onPurgeAll()}>
              {t('Удалить отозванные ({count})', {
                count: (data?.keys ?? []).filter((k) => k.revoked_at).length,
              })}
            </button>
          ) : null}
        </div>
        {loading && !data ? (
          <Loading />
        ) : (
          <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t('Имя')}</th>
                <th>{t('Группа')}</th>
                <th>{t('Использован')}</th>
                <th>{t('Истекает')}</th>
                <th>{t('Статус')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(data?.keys ?? []).map((key) => {
                const state = setupKeyState(key)
                return (
                  <tr key={key.id}>
                    <td>{key.name}</td>
                    <td>
                      {key.default_group_id
                        ? groups.find((g) => g.id === key.default_group_id)?.name ??
                          `#${key.default_group_id}`
                        : '—'}
                    </td>
                    <td>
                      {key.uses}/{key.reusable ? (key.max_uses ?? '∞') : 1}
                    </td>
                    <td className="small nowrap" title={formatDate(key.expires_at)}>
                      {formatDate(key.expires_at)}
                    </td>
                    <td>
                      <span className={`badge badge-${setupKeyStatusTone(state)}`}>
                        {setupKeyStatusLabel(state, t)}
                      </span>
                    </td>
                    <td className="actions actions-compact">
                      {state === 'active' ? (
                        <button
                          className="btn btn-sm btn-danger"
                          onClick={() => void onRevoke(key.id, key.name)}
                        >
                          {t('Отозвать')}
                        </button>
                      ) : state === 'revoked' ? (
                        <button
                          className="btn btn-sm btn-danger"
                          onClick={() => void onPurge(key.id, key.name)}
                        >
                          {t('Удалить')}
                        </button>
                      ) : (
                        <button
                          className="btn btn-sm btn-danger"
                          onClick={() => void onRemoveInactive(key)}
                        >
                          {t('Удалить')}
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          </div>
        )}
      </div>

      {createdKey ? (
        <CreatedKeyModal
          keyData={createdKey.keyData}
          initialPeerName={createdKey.peerName}
          managementUrl={data?.settings.external_url || window.location.origin}
          onClose={() => setCreatedKey(null)}
        />
      ) : null}
    </div>
  )
}

function CreatedKeyModal({
  keyData,
  initialPeerName,
  managementUrl,
  onClose,
}: {
  keyData: SetupKeySecret
  initialPeerName: string
  managementUrl: string
  onClose: () => void
}) {
  const { t } = useI18n()
  const [peerName, setPeerName] = useState(initialPeerName)
  const [copied, setCopied] = useState(false)
  const [copiedInstall, setCopiedInstall] = useState(false)
  const navigate = useNavigate()
  const effectiveName = peerName.trim() || '<peer-name>'
  const command = `sudo nebula-agent enroll --management ${managementUrl} --setup-key ${keyData.key} --name ${effectiveName}`
  const installCommand = `curl -fsSL ${managementUrl}/install.sh | sudo bash -s -- --management ${managementUrl} --setup-key ${keyData.key} --name ${effectiveName}`

  async function copy() {
    try {
      await navigator.clipboard.writeText(command)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  async function copyInstall() {
    try {
      await navigator.clipboard.writeText(installCommand)
      setCopiedInstall(true)
    } catch {
      setCopiedInstall(false)
    }
  }

  return (
    <Modal title={t('Setup key создан')} onClose={onClose} wide>
      <p className="warn-box">
        {t('Ключ показывается один раз. Скопируйте его сейчас.')}
      </p>
      <div className="code-line mono">{keyData.key}</div>
      <label>
        {t("Имя peer'а")}
        <input
          value={peerName}
          onChange={(e) => setPeerName(e.target.value)}
          placeholder="laptop-1"
        />
      </label>
      <p className="muted">{t('Установка на Linux-хост одной командой:')}</p>
      <div className="code-line mono small">{installCommand}</div>
      <div>
        <button className="btn btn-sm" onClick={() => void copyInstall()}>
          {copiedInstall ? t('Скопировано') : t('Скопировать установку')}
        </button>{' '}
        <Link className="btn btn-sm" to="/install">
          {t('Инструкция и ссылки')}
        </Link>
      </div>
      <p className="muted">{t('Если nebula-agent уже установлен — только enroll:')}</p>
      <div className="code-line mono small">{command}</div>
      <div className="form-actions">
        <button className="btn" onClick={() => void copy()}>
          {copied ? t('Скопировано') : t('Скопировать enroll')}
        </button>
        <button className="btn" onClick={onClose}>
          {t('Готово')}
        </button>
        <button
          className="btn btn-primary"
          onClick={() =>
            navigate('/install', {
              state: { setupKey: keyData.key, peerName: peerName.trim() },
            })
          }
        >
          {t('Перейти к установке')}
        </button>
      </div>
    </Modal>
  )
}
