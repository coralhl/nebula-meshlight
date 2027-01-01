import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { useI18n, type TFunction } from '../i18n'
import { api } from '../api'
import type { AgentRollout, BinaryUpdateInfo, Group, RolloutPreview } from '../types'
import type { LayoutContext } from '../layout'
import { StepUpCancelled, useStepUp } from '../stepup'
import { ErrorBox, Loading, Modal, formatDate, useAsync } from '../components/ui'

function rolloutStatusLabel(
  status: AgentRollout['status'],
  t: (key: string) => string,
): string {
  switch (status) {
    case 'active':
      return t('активен')
    case 'paused':
      return t('приостановлен')
    case 'completed':
      return t('завершён')
    case 'rolled_back':
      return t('откачен')
  }
}

function rolloutStatusTone(status: AgentRollout['status']): string {
  if (status === 'active') return 'ok'
  if (status === 'completed') return 'off'
  return 'warn'
}

function targetStateLabel(state: AgentRollout['targets'][number]['state'], t: (key: string) => string): string {
  if (state === 'updated') return t('обновлён')
  if (state === 'failed') return t('ошибка')
  return t('ожидает')
}

function targetStateTone(state: AgentRollout['targets'][number]['state']): string {
  if (state === 'updated') return 'ok'
  if (state === 'failed') return 'warn'
  return 'off'
}

function formatBytes(value: number | null): string {
  if (value === null) return '—'
  if (value > 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(1)} MB`
  if (value > 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${value} B`
}

function CopyBlock({ label, command }: { label: string; command: string }) {
  const { t } = useI18n()
  const [copied, setCopied] = useState(false)
  async function copy() {
    try {
      await navigator.clipboard.writeText(command)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    } catch {
      setCopied(false)
    }
  }
  return (
    <div className="form-stack">
      <div className="modal-toolbar" style={{ marginBottom: 0 }}>
        <span className="field-label">{label}</span>
        <button className="btn btn-sm" type="button" onClick={() => void copy()}>
          {copied ? t('Скопировано') : t('Скопировать')}
        </button>
      </div>
      <pre className="code-block">{command}</pre>
    </div>
  )
}

function CopyButton({ value }: { value: string }) {
  const { t } = useI18n()
  const [copied, setCopied] = useState(false)
  async function copy() {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    } catch {
      setCopied(false)
    }
  }
  return (
    <button
      className="icon-btn copy-btn"
      type="button"
      title={copied ? t('Скопировано') : t('Скопировать')}
      aria-label={copied ? t('Скопировано') : t('Скопировать')}
      onClick={() => void copy()}
    >
      {copied ? '✓' : '⧉'}
    </button>
  )
}

function ShortSha({ value }: { value: string | null | undefined }) {
  if (!value) return <>—</>
  return (
    <span className="sha-wrap">
      <span className="mono" title={value}>
        {value.slice(0, 8)}…
      </span>
      <CopyButton value={value} />
    </span>
  )
}

function BinaryCard({ info, origin }: { info: BinaryUpdateInfo; origin: string }) {
  const { t } = useI18n()
  const status = info.update_available
    ? t('доступно обновление')
    : info.installed
      ? t('актуально')
      : t('не найден')
  const tone = info.update_available ? 'warn' : info.installed ? 'ok' : 'off'
  const downloadUrl = info.download_url || `/downloads/${info.name}`
  return (
    <div className="card form-stack">
      <div className="modal-toolbar" style={{ marginBottom: 0 }}>
        <h2 style={{ margin: 0 }}>{info.name}</h2>
        <span className={`badge badge-${tone}`}>{status}</span>
      </div>
      <dl className="kv-grid">
        <dt>{t('Установлена')}</dt>
        <dd className="mono">{info.installed ?? '—'}</dd>
        <dt>{t('Последняя')}</dt>
        <dd className="mono">{info.latest ?? '—'}</dd>
        <dt>{t('Размер')}</dt>
        <dd>{formatBytes(info.size)}</dd>
        <dt>SHA-256</dt>
        <dd>
          <ShortSha value={info.sha256} />
        </dd>
      </dl>
      <div className="form-actions" style={{ justifyContent: 'flex-start' }}>
        <a className="btn btn-sm" href={`${origin}${downloadUrl}`} target="_blank" rel="noreferrer">
          {t('Скачать')}
        </a>
        {info.release_url ? (
          <a className="btn btn-sm" href={info.release_url} target="_blank" rel="noreferrer">
            GitHub release
          </a>
        ) : null}
      </div>
    </div>
  )
}

export default function UpdatesPage() {
  const { t } = useI18n()
  const { requestStepUp } = useStepUp()
  const { network, networks } = useOutletContext<LayoutContext>()
  const { data, error, loading, reload } = useAsync(
    async () => {
      const [updates, settings, releases, rollouts] = await Promise.all([
        api.getUpdates(network?.id ?? null),
        api.getSettings(),
        api.getAgentReleases(),
        api.getRollouts(),
      ])
      return { updates, settings, releases, rollouts }
    },
    [network?.id],
  )
  const {
    data: githubReleasesData,
    error: githubError,
    loading: githubLoading,
    reload: reloadGithubReleases,
  } = useAsync(() => api.getGithubReleases(), [])
  const updates = data?.updates ?? null
  const origin = data?.settings.external_url || window.location.origin

  const [actionError, setActionError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [tab, setTab] = useState<'rollout' | 'binaries' | 'manual'>('rollout')
  const [releaseId, setReleaseId] = useState('')
  const [scopeNetworkId, setScopeNetworkIdState] = useState(
    network?.id ? String(network.id) : '',
  )
  const scopeManualRef = useRef(false)
  const setScopeNetworkId = (value: string) => {
    scopeManualRef.current = true
    setScopeNetworkIdState(value)
  }
  useEffect(() => {
    if (!scopeManualRef.current && network?.id) {
      setScopeNetworkIdState(String(network.id))
    }
  }, [network?.id])
  const [groupId, setGroupId] = useState('')
  const [canaryPercent, setCanaryPercent] = useState('10')
  const [groups, setGroups] = useState<Group[]>([])
  const [preview, setPreview] = useState<RolloutPreview | null>(null)
  const [previewError, setPreviewError] = useState<unknown>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [confirmPreview, setConfirmPreview] = useState<RolloutPreview | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [githubTag, setGithubTag] = useState('')
  const githubReleases = githubReleasesData ?? []
  const downloadableGithubReleases = githubReleases.filter((item) => item.downloadable)
  const selectedGithubTag = downloadableGithubReleases.some((item) => item.tag === githubTag)
    ? githubTag
    : (downloadableGithubReleases.find((item) => !item.downloaded) ??
        downloadableGithubReleases[0])?.tag ?? ''

  useEffect(() => {
    setGroupId('')
    if (!scopeNetworkId) {
      setGroups([])
      return
    }
    let cancelled = false
    api
      .listGroups(Number(scopeNetworkId))
      .then((page) => {
        if (!cancelled) setGroups(page.items)
      })
      .catch(() => {
        if (!cancelled) setGroups([])
      })
    return () => {
      cancelled = true
    }
  }, [scopeNetworkId])

  const releases = data?.releases ?? []
  const sortedReleases = [...releases].sort((a, b) => {
    const ta = Date.parse(a.published_at || a.created_at)
    const tb = Date.parse(b.published_at || b.created_at)
    if (Number.isFinite(ta) && Number.isFinite(tb) && ta !== tb) return tb - ta
    return b.id - a.id
  })
  const selectedReleaseId = releaseId || (sortedReleases[0] ? String(sortedReleases[0].id) : '')
  const rollouts = data?.rollouts ?? []
  const activeRollout =
    rollouts.find((r) => r.status === 'active' || r.status === 'paused') ?? null
  const historyRollouts = rollouts
    .filter((r) => r.status === 'completed' || r.status === 'rolled_back')
    .slice(0, 8)

  function rolloutRequestBody() {
    return {
      release_id: Number(selectedReleaseId),
      network_id: scopeNetworkId ? Number(scopeNetworkId) : null,
      group_id: groupId ? Number(groupId) : null,
      canary_percent: Number(canaryPercent),
    }
  }

  const canaryValue = Number(canaryPercent)
  const canaryValid =
    canaryPercent.trim() !== '' &&
    Number.isInteger(canaryValue) &&
    canaryValue >= 1 &&
    canaryValue <= 100

  useEffect(() => {
    if (!data || activeRollout || !selectedReleaseId || !canaryValid) {
      setPreview(null)
      setPreviewError(null)
      setPreviewLoading(false)
      return
    }
    let cancelled = false
    setPreviewLoading(true)
    const timer = window.setTimeout(() => {
      api
        .previewRollout({
          release_id: Number(selectedReleaseId),
          network_id: scopeNetworkId ? Number(scopeNetworkId) : null,
          group_id: groupId ? Number(groupId) : null,
          canary_percent: Number(canaryPercent),
        })
        .then((result) => {
          if (cancelled) return
          setPreview(result)
          setPreviewError(null)
        })
        .catch((err) => {
          if (cancelled) return
          setPreview(null)
          setPreviewError(err)
        })
        .finally(() => {
          if (!cancelled) setPreviewLoading(false)
        })
    }, 250)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, activeRollout, selectedReleaseId, scopeNetworkId, groupId, canaryPercent])

  function rolloutScopeLabel(rollout: AgentRollout): string {
    const parts = [
      rollout.network_name ?? (rollout.network_id !== null ? `#${rollout.network_id}` : null),
      rollout.group_name ?? (rollout.group_id !== null ? `#${rollout.group_id}` : null),
    ].filter(Boolean)
    return parts.length ? parts.join(' / ') : t('Все сети')
  }

  async function handleScan() {
    setActionError(null)
    setNotice(null)
    setBusy('scan')
    try {
      const stepUpToken = await requestStepUp()
      const result = await api.scanAgentReleases(stepUpToken)
      await reload()
      const base = t('Найдено релизов: {count}', { count: result.releases.length })
      if (result.errors.length > 0) {
        const extra = result.errors.length > 1 ? ` (+${result.errors.length - 1})` : ''
        setNotice(`${base}. ${t('Ошибка: {error}', { error: result.errors[0] })}${extra}`)
      } else {
        setNotice(base)
      }
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    } finally {
      setBusy(null)
    }
  }

  async function handleRolloutAction(
    id: number,
    action: 'pause' | 'resume' | 'rollback',
  ) {
    if (
      action === 'rollback' &&
      !window.confirm(t('Откатить rollout и вернуть агентов на предыдущий релиз?'))
    ) {
      return
    }
    setActionError(null)
    setNotice(null)
    setBusy(action)
    try {
      const stepUpToken = await requestStepUp()
      if (action === 'pause') await api.pauseRollout(id, stepUpToken)
      else if (action === 'resume') await api.resumeRollout(id, stepUpToken)
      else await api.rollbackRollout(id, stepUpToken)
      await reload()
      setNotice(
        action === 'pause'
          ? t('Rollout приостановлен')
          : action === 'resume'
            ? t('Rollout возобновлён')
            : t('Запущен откат rollout'),
      )
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    } finally {
      setBusy(null)
    }
  }

  async function handleDeleteRelease(id: number, version: string) {
    if (!window.confirm(t('Удалить скачанный релиз {version} с хоста?', { version }))) {
      return
    }
    setActionError(null)
    setNotice(null)
    setBusy(`delete-${id}`)
    try {
      const stepUpToken = await requestStepUp()
      await api.deleteAgentRelease(id, stepUpToken)
      setNotice(t('Релиз {version} удалён с хоста', { version }))
      await Promise.all([reload(), reloadGithubReleases()])
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    } finally {
      setBusy(null)
    }
  }

  async function handleDownloadGithubRelease() {
    if (!selectedGithubTag) return
    setActionError(null)
    setNotice(null)
    setBusy('github')
    try {
      const stepUpToken = await requestStepUp()
      const release = await api.downloadGithubRelease(selectedGithubTag, stepUpToken)
      setNotice(
        t('Релиз {version} скачан с GitHub и зарегистрирован', {
          version: release.version,
        }),
      )
      await Promise.all([reload(), reloadGithubReleases()])
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    } finally {
      setBusy(null)
    }
  }

  async function handleStartRollout(e: FormEvent) {
    e.preventDefault()
    if (!selectedReleaseId) return
    if (!canaryValid) {
      setActionError(t('Canary должен быть целым числом от 1 до 100'))
      return
    }
    setActionError(null)
    setNotice(null)
    setBusy('preview-confirm')
    try {
      const fresh = await api.previewRollout(rolloutRequestBody())
      setConfirmPreview(fresh)
      setConfirmOpen(true)
    } catch (err) {
      setActionError(err)
    } finally {
      setBusy(null)
    }
  }

  async function confirmStartRollout() {
    if (!confirmPreview) return
    setActionError(null)
    setNotice(null)
    setBusy('start')
    try {
      const stepUpToken = await requestStepUp()
      await api.createRollout(rolloutRequestBody(), stepUpToken)
      setConfirmOpen(false)
      setConfirmPreview(null)
      await reload()
      setNotice(t('Rollout запущен'))
    } catch (err) {
      if (!(err instanceof StepUpCancelled)) setActionError(err)
    } finally {
      setBusy(null)
    }
  }

  const agentUpdateCommand = updates?.nebula_agent?.sha256
    ? `curl -fsSL ${origin}/update-agent.sh | sudo bash -s -- \\\n  --download-base ${origin}/downloads \\\n  --sha256 ${updates.nebula_agent.sha256}`
    : `curl -fsSL ${origin}/update-agent.sh | sudo bash -s -- --download-base ${origin}/downloads`

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Обновления')}</h1>
          <p className="muted">{t('Агенты, подписанные релизы и бинарники control plane')}</p>
        </div>
        <button className="btn" onClick={() => void reload()}>
          {t('Проверить обновления')}
        </button>
      </div>
      <ErrorBox error={error} />
      <ErrorBox error={actionError} />
      {notice ? <div className="notice-box">{notice}</div> : null}
      {loading && !data ? <Loading /> : null}

      <div className="updates-tabs" role="tablist" aria-label={t('Обновления')}>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'rollout'}
          className={`updates-tab${tab === 'rollout' ? ' active' : ''}`}
          onClick={() => setTab('rollout')}
        >
          {t('Rollout агентов')}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'binaries'}
          className={`updates-tab${tab === 'binaries' ? ' active' : ''}`}
          onClick={() => setTab('binaries')}
        >
          {t('Бинарники control plane')}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'manual'}
          className={`updates-tab${tab === 'manual' ? ' active' : ''}`}
          onClick={() => setTab('manual')}
        >
          {t('Ручная установка')}
        </button>
      </div>

      {tab === 'rollout' && data ? (
        <>
          <div className="card form-stack">
            <div className="modal-toolbar" style={{ marginBottom: 0 }}>
              <h2 style={{ margin: 0 }}>{t('Staged rollout агента')}</h2>
              {activeRollout ? (
                <span className={`badge badge-${rolloutStatusTone(activeRollout.status)}`}>
                  {rolloutStatusLabel(activeRollout.status, t)}
                </span>
              ) : null}
            </div>
            {activeRollout ? (
              <>
                <div className="modal-toolbar" style={{ marginBottom: 0 }}>
                  <div>
                    <strong className="mono">{activeRollout.release_version}</strong>
                  </div>
                  <div className="form-actions" style={{ margin: 0 }}>
                    {activeRollout.status === 'active' ? (
                      <button
                        className="btn btn-sm"
                        type="button"
                        disabled={busy !== null}
                        onClick={() => void handleRolloutAction(activeRollout.id, 'pause')}
                      >
                        {busy === 'pause' ? t('Пауза...') : t('Пауза')}
                      </button>
                    ) : null}
                    {activeRollout.status === 'paused' ? (
                      <button
                        className="btn btn-sm btn-primary"
                        type="button"
                        disabled={busy !== null}
                        onClick={() => void handleRolloutAction(activeRollout.id, 'resume')}
                      >
                        {busy === 'resume' ? t('Возобновление...') : t('Возобновить')}
                      </button>
                    ) : null}
                    <button
                      className="btn btn-sm btn-danger"
                      type="button"
                      disabled={busy !== null}
                      onClick={() => void handleRolloutAction(activeRollout.id, 'rollback')}
                    >
                      {busy === 'rollback' ? t('Откат...') : t('Откатить')}
                    </button>
                  </div>
                </div>
                <dl className="kv-grid">
                  <dt>{t('Версия релиза')}</dt>
                  <dd className="mono">{activeRollout.release_version}</dd>
                  {activeRollout.previous_release_version ? (
                    <>
                      <dt>{t('Предыдущая версия')}</dt>
                      <dd className="mono">{activeRollout.previous_release_version}</dd>
                    </>
                  ) : null}
                  <dt>{t('Область')}</dt>
                  <dd>{rolloutScopeLabel(activeRollout)}</dd>
                  <dt>Canary</dt>
                  <dd>{activeRollout.canary_percent}%</dd>
                  <dt>{t('Прогресс')}</dt>
                  <dd>
                    {t('обновлено {updated} из {total}, ожидает {pending}, ошибок {failed}', {
                      updated: activeRollout.progress.updated,
                      total: activeRollout.progress.total,
                      pending: activeRollout.progress.pending,
                      failed: activeRollout.progress.failed,
                    })}
                  </dd>
                  {activeRollout.pause_reason ? (
                    <>
                      <dt>{t('Причина паузы')}</dt>
                      <dd>{activeRollout.pause_reason}</dd>
                    </>
                  ) : null}
                </dl>
                {activeRollout.targets.length > 0 ? (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Peer</th>
                          <th>{t('Сеть')}</th>
                          <th>{t('Состояние')}</th>
                          <th>{t('Ошибка')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {activeRollout.targets.map((target) => (
                          <tr key={`${target.network_id}-${target.peer_id}`}>
                            <td>
                              {target.peer_name ?? `#${target.peer_id}`}
                              <div className="muted small">#{target.peer_id}</div>
                            </td>
                            <td>
                              {networks.find((n) => n.id === target.network_id)?.name ??
                                `#${target.network_id}`}
                            </td>
                            <td>
                              <span className={`badge badge-${targetStateTone(target.state)}`}>
                                {targetStateLabel(target.state, t)}
                              </span>
                            </td>
                            <td className="small">{target.last_error ?? '—'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}
              </>
            ) : sortedReleases.length === 0 ? (
              <div className="form-stack">
                <p className="muted" style={{ margin: 0 }}>
                  {t('Пока нет подписанных релизов. Опубликуйте релиз и обновите список.')}
                </p>
                <details className="help-details">
                  <summary>{t('Как опубликовать релиз')}</summary>
                  <div className="form-stack" style={{ marginTop: 8 }}>
                    <p className="muted small" style={{ margin: 0 }}>
                      {t('Положите manifest.json, manifest.json.signature и бинарники в /app/releases/<version>/ на сервере, затем нажмите «Найти релизы в каталоге».')}
                    </p>
                    <CopyBlock
                      label={t('Подпись релиза')}
                      command="python3 scripts/sign_agent_release.py --version 0.8.0 --dist dist"
                    />
                  </div>
                </details>
              </div>
            ) : (
              <form className="form-stack" onSubmit={handleStartRollout}>
                <div className="form-grid">
                  <label>
                    {t('Релиз')}
                    <select
                      value={selectedReleaseId}
                      onChange={(e) => setReleaseId(e.target.value)}
                    >
                      {sortedReleases.map((release) => (
                        <option key={release.id} value={release.id}>
                          {release.version}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t('Сеть')}
                    <select
                      value={scopeNetworkId}
                      onChange={(e) => setScopeNetworkId(e.target.value)}
                    >
                      <option value="">{t('Все сети')}</option>
                      {networks.map((n) => (
                        <option key={n.id} value={n.id}>
                          {n.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t('Группа (необязательно)')}
                    <select
                      value={groupId}
                      onChange={(e) => setGroupId(e.target.value)}
                      disabled={!scopeNetworkId}
                    >
                      <option value="">{t('Все группы')}</option>
                      {groups.map((group) => (
                        <option key={group.id} value={group.id}>
                          {group.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {t('Canary, %')}
                    <input
                      type="number"
                      min={1}
                      max={100}
                      step={1}
                      value={canaryPercent}
                      onChange={(e) => setCanaryPercent(e.target.value)}
                      required
                    />
                  </label>
                </div>
                <div className="form-actions">
                  <button className="btn btn-primary" type="submit" disabled={busy !== null || !canaryValid}>
                    {busy === 'preview-confirm' ? t('Проверка целей...') : t('Проверить и запустить rollout')}
                  </button>
                </div>
                <RolloutPreviewPanel
                  preview={preview}
                  loading={previewLoading}
                  error={previewError}
                  t={t}
                />
              </form>
            )}

            {historyRollouts.length > 0 ? (
              <div className="form-stack">
                <h3>{t('История rollout')}</h3>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>{t('Версия')}</th>
                        <th>{t('Статус')}</th>
                        <th>{t('Прогресс')}</th>
                        <th>{t('Область')}</th>
                        <th>{t('Обновлён')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {historyRollouts.map((rollout) => (
                        <tr key={rollout.id}>
                          <td className="mono">{rollout.release_version}</td>
                          <td>
                            <span className={`badge badge-${rolloutStatusTone(rollout.status)}`}>
                              {rolloutStatusLabel(rollout.status, t)}
                            </span>
                          </td>
                          <td>
                            {rollout.progress.updated}/{rollout.progress.total}
                          </td>
                          <td>{rolloutScopeLabel(rollout)}</td>
                          <td className="small">{formatDate(rollout.completed_at || rollout.updated_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : null}
          </div>

          <div className="card form-stack">
            <div className="modal-toolbar" style={{ marginBottom: 0 }}>
              <h2 style={{ margin: 0 }}>{t('Подписанные релизы агента')}</h2>
              <button
                className="btn btn-sm"
                type="button"
                disabled={busy !== null}
                onClick={() => void handleScan()}
              >
                {busy === 'scan' ? t('Сканирование...') : t('Найти релизы в каталоге')}
              </button>
            </div>
            <div className="github-release-picker filters">
              <label>
                {t('Релиз на GitHub')}
                <select
                  value={selectedGithubTag}
                  onChange={(e) => setGithubTag(e.target.value)}
                  disabled={githubLoading || githubReleases.length === 0 || busy !== null}
                >
                  {downloadableGithubReleases.length === 0 ? (
                    <option value="">{t('Нет подписанных релизов')}</option>
                  ) : null}
                  {githubReleases.map((item) => (
                    <option key={item.tag} value={item.tag} disabled={!item.downloadable}>
                      {item.tag}
                      {item.downloadable
                        ? `${item.downloaded ? ` — ${t('скачан')}` : ''}${
                            item.registered ? ` — ${t('зарегистрирован')}` : ''
                          }`
                        : ` — ${t('нет manifest.json и подписи')}`}
                    </option>
                  ))}
                </select>
              </label>
              <button
                className="btn btn-primary"
                type="button"
                disabled={!selectedGithubTag || busy !== null || githubLoading}
                onClick={() => void handleDownloadGithubRelease()}
              >
                {busy === 'github' ? t('Скачивание...') : t('Скачать с GitHub')}
              </button>
              <button
                className="btn"
                type="button"
                disabled={githubLoading || busy !== null}
                onClick={() => void reloadGithubReleases()}
              >
                {t('Обновить список')}
              </button>
            </div>
            {githubError ? <ErrorBox error={githubError} /> : null}
            {githubLoading && !githubReleasesData ? (
              <Loading text={t('Загружаем релизы с GitHub...')} />
            ) : null}
            {!githubLoading && !githubError && downloadableGithubReleases.length === 0 ? (
              <p className="muted small" style={{ margin: 0 }}>
                {t('На GitHub нет релизов с manifest.json и подписью.')}
              </p>
            ) : null}
            {sortedReleases.length === 0 ? (
              <p className="muted" style={{ margin: 0 }}>
                {t('Релизы пока не зарегистрированы.')}
              </p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>{t('Версия')}</th>
                      <th>{t('Платформы')}</th>
                      <th>Manifest SHA-256</th>
                      <th>{t('Артефактов')}</th>
                      <th>{t('Создан')}</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {sortedReleases.map((release) => (
                      <tr key={release.id}>
                        <td className="mono">{release.version}</td>
                        <td className="small">
                          {release.artifacts.length > 0
                            ? release.artifacts.map((artifact) => `${artifact.os}/${artifact.arch}`).join(', ')
                            : '—'}
                        </td>
                        <td>
                          <ShortSha value={release.manifest_sha256} />
                        </td>
                        <td>{release.artifacts.length}</td>
                        <td className="small">{formatDate(release.created_at)}</td>
                        <td className="actions">
                          <button
                            className="btn btn-sm btn-danger"
                            type="button"
                            disabled={
                              busy !== null ||
                              Boolean(
                                activeRollout &&
                                  (activeRollout.release_id === release.id ||
                                    activeRollout.previous_release_id === release.id),
                              )
                            }
                            title={
                              activeRollout &&
                              (activeRollout.release_id === release.id ||
                                activeRollout.previous_release_id === release.id)
                                ? t('Релиз используется активным rollout')
                                : undefined
                            }
                            onClick={() => void handleDeleteRelease(release.id, release.version)}
                          >
                            {busy === `delete-${release.id}`
                              ? t('Удаление...')
                              : t('Удалить с хоста')}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {updates ? (
            <div className="card form-stack">
              <div className="modal-toolbar" style={{ marginBottom: 0 }}>
                <h2 style={{ margin: 0 }}>{t("Агенты на peer'ах")}</h2>
                <span className="muted small">
                  {t('Версия пакета: {version}', {
                    version: updates.nebula_agent.latest ?? updates.nebula_agent.installed ?? '—',
                  })}{'; '}
                  {t('актуально {upToDate}, устарело {outdated}, неизвестно {unknown}', {
                    upToDate: updates.peers.up_to_date,
                    outdated: updates.peers.outdated,
                    unknown: updates.peers.unknown,
                  })}
                </span>
              </div>
              {updates.peers.items.length > 0 ? (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Peer</th>
                        <th>IP</th>
                        <th>{t('Версия агента')}</th>
                        <th>{t('ОС/архитектура')}</th>
                        <th>{t('Статус')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {updates.peers.items.map((peer) => (
                        <tr key={peer.peer_id}>
                          <td>{peer.name}</td>
                          <td className="mono nowrap">{peer.ip}</td>
                          <td className="mono">{peer.agent_version || '—'}</td>
                          <td className="small">
                            {peer.os
                              ? `${peer.os}${peer.arch ? `/${peer.arch}` : ''}${peer.os_version ? ` · ${peer.os_version}` : ''}`
                              : '—'}
                          </td>
                          <td>
                            <span
                              className={`badge ${
                                peer.status === 'up_to_date'
                                  ? 'badge-ok'
                                  : peer.status === 'outdated'
                                    ? 'badge-warn'
                                    : 'badge-off'
                              }`}
                            >
                              {peer.status === 'up_to_date'
                                ? t('актуально')
                                : peer.status === 'outdated'
                                  ? t('устарел')
                                  : t('неизвестно')}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="muted" style={{ margin: 0 }}>
                  {t("В сети пока нет peer'ов.")}
                </p>
              )}
            </div>
          ) : null}
        </>
      ) : null}

      {confirmOpen && confirmPreview ? (
        <Modal
          title={t('Подтверждение запуска rollout')}
          onClose={() => {
            if (busy !== 'start') {
              setConfirmOpen(false)
              setConfirmPreview(null)
            }
          }}
          wide
        >
          <div className="form-stack">
            <p className="muted" style={{ margin: 0 }}>
              {t(
                'Релиз {version}, область: {scope}. Обновление затронет {count} peer\'ов (canary {percent}%).',
                {
                  version: confirmPreview.release_version,
                  scope:
                    [
                      confirmPreview.network_name ??
                        (confirmPreview.network_id !== null ? `#${confirmPreview.network_id}` : null),
                      confirmPreview.group_name ??
                        (confirmPreview.group_id !== null ? `#${confirmPreview.group_id}` : null),
                    ]
                      .filter(Boolean)
                      .join(' / ') || t('Все сети'),
                  count: confirmPreview.canary_count,
                  percent: confirmPreview.canary_percent,
                },
              )}
            </p>
            <RolloutPreviewPanel preview={confirmPreview} loading={false} error={null} t={t} />
            <div className="form-actions">
              <button
                type="button"
                className="btn"
                disabled={busy === 'start'}
                onClick={() => {
                  setConfirmOpen(false)
                  setConfirmPreview(null)
                }}
              >
                {t('Отмена')}
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={
                  busy !== null ||
                  confirmPreview.canary_count === 0 ||
                  confirmPreview.active_rollout_id !== null
                }
                onClick={() => void confirmStartRollout()}
              >
                {busy === 'start' ? t('Запуск...') : t('Подтвердить и запустить')}
              </button>
            </div>
          </div>
        </Modal>
      ) : null}

      {tab === 'binaries' ? (
        updates ? (
          <>
            {updates.github_error ? (
              <div className="warn-box">
                {t('Не удалось проверить последний релиз Nebula на GitHub: {error}', {
                  error: updates.github_error,
                })}
              </div>
            ) : null}
            <div className="stat-grid">
              <div className="stat-card">
                <div className="stat-value">{updates.nebula.installed ?? '—'}</div>
                <div className="stat-label">{t('Nebula установлена')}</div>
              </div>
              <div className="stat-card">
                <div className="stat-value">{updates.nebula.latest ?? '—'}</div>
                <div className="stat-label">{t('Nebula последняя')}</div>
              </div>
              <div className="stat-card">
                <div className="stat-value">{updates.nebula_agent.latest ?? updates.nebula_agent.installed ?? '—'}</div>
                <div className="stat-label">{t('Агент (пакет)')}</div>
              </div>
              <div className="stat-card">
                <div className="stat-value">{updates.peers.outdated}</div>
                <div className="stat-label">{t('Агентов устарело')}</div>
              </div>
            </div>
            <div className="form-grid">
              <BinaryCard info={updates.nebula} origin={origin} />
              <BinaryCard info={updates.nebula_cert} origin={origin} />
              <BinaryCard info={updates.nebula_agent} origin={origin} />
            </div>
            <div className="card">
              <h2>{t('Обновление control plane')}</h2>
              <p className="muted small" style={{ margin: 0 }}>
                {t('Бинарники')} <span className="mono">nebula</span>,{' '}
                <span className="mono">nebula-cert</span> {t('и')}{' '}
                <span className="mono">nebula-agent</span> {t('берутся из каталога')}{' '}
                <span className="mono">bin/</span>.
              </p>
              <details className="help-details">
                <summary>{t('Как обновить control plane')}</summary>
                <p className="muted small" style={{ margin: '8px 0 0' }}>
                  {t('Замените файлы в bin/ и пересоберите контейнер или перезапустите сервис. Последнее изменение проверки: {date}.', {
                    date: formatDate(new Date().toISOString()),
                  })}
                </p>
              </details>
            </div>
          </>
        ) : null
      ) : null}

      {tab === 'manual' ? (
        <>
          <div className="card form-stack">
            <h2>{t('Обновление агента на Linux-хосте (одной командой)')}</h2>
            <CopyBlock label={t('Команда')} command={agentUpdateCommand} />
            <p className="muted small" style={{ margin: 0 }}>
              {t('На агентах версии 0.2.0+ также работает локальная команда')}{' '}
              <span className="mono">sudo nebula-agent update</span>.{' '}
              {t('Обновление заменяет бинарник и перезапускает сервис')}{' '}
              <span className="mono">nebula-agent</span>;{' '}
              {t("конфигурация и ключи на peer'е сохраняются.")}
            </p>
          </div>
          <div className="card form-stack">
            <h2>{t("Установка новых peer'ов")}</h2>
            <p className="muted small" style={{ margin: 0 }}>
              {t('Команда установки и ссылки на бинарники собраны на отдельной странице.')}
            </p>
            <div>
              <Link className="btn" to="/install">
                {t("Открыть установку peer'ов")}
              </Link>
            </div>
          </div>
        </>
      ) : null}
    </div>
  )
}

function RolloutPreviewPanel({
  preview,
  loading,
  error,
  t,
}: {
  preview: RolloutPreview | null
  loading: boolean
  error: unknown
  t: TFunction
}) {
  return (
    <div className="rollout-preview form-stack">
      <div className="modal-toolbar" style={{ marginBottom: 0 }}>
        <strong>{t('Цели обновления')}</strong>
        {loading ? <span className="muted small">{t('Обновляем список...')}</span> : null}
      </div>
      <ErrorBox error={error} />
      {!preview ? (
        loading ? <Loading text={t('Проверяем цели rollout...')} /> : null
      ) : (
        <>
          <div className="rollout-preview-stats">
            <div className="rollout-preview-stat">
              <strong>{preview.candidate_count}</strong>
              <span className="muted small">{t('кандидатов в области')}</span>
            </div>
            <div className="rollout-preview-stat">
              <strong>{preview.canary_count}</strong>
              <span className="muted small">
                {t('в первую волну ({percent}%)', { percent: preview.canary_percent })}
              </span>
            </div>
            <div className="rollout-preview-stat">
              <strong>{preview.unsupported_count}</strong>
              <span className="muted small">{t('без артефакта для ОС/арх.')}</span>
            </div>
          </div>
          {preview.previous_release_version ? (
            <p className="muted small" style={{ margin: 0 }}>
              {t('Предыдущий релиз для отката: {version}', { version: preview.previous_release_version })}
            </p>
          ) : (
            <p className="muted small" style={{ margin: 0 }}>
              {t('Предыдущий релиз не найден: откат этой области будет недоступен.')}
            </p>
          )}
          {preview.active_rollout_id !== null ? (
            <div className="warn-box small">
              {t('Уже есть активный rollout (#{id}). Запуск нового будет отклонён.', {
                id: preview.active_rollout_id,
              })}
            </div>
          ) : null}
          {preview.candidate_count === 0 ? (
            <div className="warn-box small">
              {t('Нет активных peer\'ов с поддерживаемой ОС/архитектурой в выбранной области.')}
            </div>
          ) : null}
          {preview.candidates.length > 0 ? (
            <div className="table-wrap rollout-preview-table">
              <table>
                <thead>
                  <tr>
                    <th>Peer</th>
                    <th>{t('Сеть')}</th>
                    <th>{t('ОС/архитектура')}</th>
                    <th>{t('Версия агента')}</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.candidates.map((candidate) => (
                    <tr key={`${candidate.network_id}-${candidate.peer_id}`}>
                      <td>{candidate.peer_name}</td>
                      <td className="small">{candidate.network_name ?? `#${candidate.network_id}`}</td>
                      <td className="mono small">
                        {candidate.os ? `${candidate.os}/${candidate.arch ?? '?'}` : '—'}
                      </td>
                      <td className="mono small">
                        {candidate.agent_version || '—'}
                        {candidate.already_on_release ? (
                          <>
                            {' '}
                            <span className="badge badge-ok">{t('уже на релизе')}</span>
                          </>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {preview.canary_count < preview.candidate_count ? (
            <p className="muted small" style={{ margin: 0 }}>
              {t('Точный состав первой волны выбирается при запуске из {total} кандидатов.', {
                total: preview.candidate_count,
              })}
            </p>
          ) : null}
        </>
      )}
    </div>
  )
}
