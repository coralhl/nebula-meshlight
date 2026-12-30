import { useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import { useI18n } from '../i18n'
import { api } from '../api'
import type { BinaryUpdateInfo } from '../types'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, formatDate, useAsync } from '../components/ui'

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
        <dd className="mono small break-all">{info.sha256 ?? '—'}</dd>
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
  const { network, networks } = useOutletContext<LayoutContext>()
  const { data, error, loading, reload } = useAsync(
    async () => {
      const [updates, settings] = await Promise.all([
        api.getUpdates(network?.id ?? null),
        api.getSettings(),
      ])
      return { updates, settings }
    },
    [network?.id],
  )
  const updates = data?.updates ?? null
  const origin = data?.settings.external_url || window.location.origin

  const agentUpdateCommand = updates?.nebula_agent?.sha256
    ? `curl -fsSL ${origin}/update-agent.sh | sudo bash -s -- \\\n  --download-base ${origin}/downloads \\\n  --sha256 ${updates.nebula_agent.sha256}`
    : `curl -fsSL ${origin}/update-agent.sh | sudo bash -s -- --download-base ${origin}/downloads`

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t('Обновления')}</h1>
          <p className="muted">
            {t('Проверка версий бинарников Nebula и агента')}
            {network ? ` ${t('для сети {name}', { name: network.name })}` : ''}
          </p>
        </div>
        <button className="btn" onClick={() => void reload()}>
          {t('Проверить обновления')}
        </button>
      </div>
      <ErrorBox error={error} />
      {loading && !data ? <Loading /> : null}

      {updates?.github_error ? (
        <div className="warn-box">
          {t('Не удалось проверить последний релиз Nebula на GitHub: {error}', {
            error: updates.github_error,
          })}
        </div>
      ) : null}

      {updates ? (
        <>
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
              <div className="stat-value">{updates.nebula_agent.installed ?? '—'}</div>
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

          <div className="card form-stack">
            <h2>{t("Агенты на peer'ах")}</h2>
            <p className="muted">
              {t('Актуальная версия пакета агента:')}{' '}
              <span className="mono">{updates.nebula_agent.installed ?? '—'}</span>.{' '}
              {t('Актуально: {upToDate}, устарело: {outdated}, неизвестно: {unknown}.', {
                upToDate: updates.peers.up_to_date,
                outdated: updates.peers.outdated,
                unknown: updates.peers.unknown,
              })}
            </p>
            <CopyBlock
              label={t('Обновление агента на Linux-хосте (одной командой)')}
              command={agentUpdateCommand}
            />
            <p className="muted small">
              {t('На агентах версии 0.2.0+ также работает локальная команда')}{' '}
              <span className="mono">sudo nebula-agent update</span>.{' '}
              {t('Обновление заменяет бинарник и перезапускает сервис')}{' '}
              <span className="mono">nebula-agent</span>;{' '}
              {t("конфигурация и ключи на peer'е сохраняются.")}
            </p>
            {updates.peers.items.length > 0 ? (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Peer</th>
                      <th>{t('Сеть')}</th>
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
                        <td>
                          {networks.find((n) => n.id === peer.network_id)?.name ??
                            `#${peer.network_id}`}
                        </td>
                        <td className="mono">{peer.ip}</td>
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
              <p className="muted">{t("В сети пока нет peer'ов.")}</p>
            )}
          </div>

          <div className="card">
            <h2>{t('Обновление control plane')}</h2>
            <p className="muted">
              {t('Бинарники')} <span className="mono">nebula</span>,{' '}
              <span className="mono">nebula-cert</span> {t('и')}{' '}
              <span className="mono">nebula-agent</span> {t('берутся из каталога')}{' '}
              <span className="mono">bin/</span> {t('при старте/сборке. Чтобы обновить их на control plane: замените файлы в')}{' '}
              <span className="mono">bin/</span>, {t('пересоберите контейнер или перезапустите сервис. Последнее изменение проверки:')}{' '}
              {formatDate(new Date().toISOString())}.
            </p>
          </div>
        </>
      ) : null}
    </div>
  )
}
