import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, NoNetwork, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

function CopyBlock({
  label,
  command,
}: {
  label: string
  command: string
}) {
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
        <button
          className="icon-btn copy-btn"
          type="button"
          title={copied ? t('Скопировано') : t('Скопировать')}
          aria-label={copied ? t('Скопировано') : t('Скопировать')}
          onClick={() => void copy()}
        >
          {copied ? '✓' : '⧉'}
        </button>
      </div>
      <pre className="code-block">{command}</pre>
    </div>
  )
}

export default function InstallPage() {
  const { network } = useOutletContext<LayoutContext>()
  const { t } = useI18n()
  const location = useLocation()
  const navigate = useNavigate()
  const { data: settings, error, loading } = useAsync(
    () => api.getSettings(),
    [],
  )
  const [setupKey, setSetupKey] = useState('')
  const [peerName, setPeerName] = useState('')
  const [hostname, setHostname] = useState('')
  const [serviceMode, setServiceMode] = useState<'systemd' | 'direct'>('systemd')
  const [prefilled, setPrefilled] = useState(false)

  useEffect(() => {
    const state = location.state as { setupKey?: string; peerName?: string } | null
    if (!state) return
    if (state.setupKey) setSetupKey(state.setupKey)
    if (state.peerName) setPeerName(state.peerName)
    setPrefilled(true)
    navigate(location.pathname, { replace: true, state: null })
  }, [location.state, location.pathname, navigate])

  if (!network) return <NoNetwork />

  const origin = window.location.origin
  const managementUrl = settings?.external_url || origin
  const keyValue = setupKey.trim() || '<setup-key>'
  const nameValue = peerName.trim() || '<peer-name>'
  const hostnameFlag = hostname.trim() ? ` \\\n  --hostname ${hostname.trim()}` : ''
  const modeFlag = serviceMode === 'direct' ? ' \\\n  --service-mode direct' : ''

  const oneLineCommand =
    `curl -fsSL ${managementUrl}/install.sh | sudo bash -s -- \\\n` +
    `  --management ${managementUrl} \\\n` +
    `  --setup-key ${keyValue} \\\n` +
    `  --name ${nameValue}${hostnameFlag}${modeFlag}`

  const manualEnroll =
    `sudo nebula-agent enroll \\\n` +
    `  --management ${managementUrl} \\\n` +
    `  --setup-key ${keyValue} \\\n` +
    `  --name ${nameValue}${hostnameFlag}${modeFlag}`

  const downloads = [
    { file: 'nebula-agent', desc: t('агент управления peer') },
    { file: 'nebula', desc: t('демон Nebula') },
    { file: 'nebula-cert', desc: t('утилита сертификатов') },
    { file: 'nebula.service', desc: t('systemd unit демона') },
    { file: 'nebula-agent.service', desc: t('systemd unit агента') },
  ]

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t("Установка peer'ов")}</h1>
          <p className="muted">
            {t('Подключение Linux-хоста к сети {name} одной командой или вручную', {
              name: network.name,
            })}
          </p>
        </div>
      </div>
      <ErrorBox error={error} />
      {loading && !settings ? <Loading /> : null}
      {prefilled ? (
        <div className="notice-box">
          {t(
            "Setup key и имя peer'а подставлены из формы создания ключа. Скопируйте команду установки ниже.",
          )}
        </div>
      ) : null}

      <div className="card form-stack">
        <h2>{t('Параметры подключения')}</h2>
        <p className="muted small" style={{ margin: 0 }}>
          {t('Control plane:')} <span className="mono">{managementUrl}</span> ·{' '}
          <Link to="/setup-keys">{t('Создать setup key')}</Link>
        </p>
        <div className="form-grid">
          <label>
            {t('Ключ установки (setup key)')}
            <input
              value={setupKey}
              onChange={(e) => setSetupKey(e.target.value)}
              placeholder="nbsk_..."
            />
          </label>
          <label>
            {t("Имя peer'а")}
            <input
              value={peerName}
              onChange={(e) => setPeerName(e.target.value)}
              placeholder="laptop-1"
            />
          </label>
          <label>
            {t('Hostname (опционально)')}
            <input
              value={hostname}
              onChange={(e) => setHostname(e.target.value)}
              placeholder="laptop-1"
            />
          </label>
          <label>
            {t('Режим сервиса')}
            <select
              value={serviceMode}
              onChange={(e) => setServiceMode(e.target.value as 'systemd' | 'direct')}
            >
              <option value="systemd">systemd</option>
              <option value="direct">direct</option>
            </select>
            <span className="field-hint">
              {t('systemd — обычный Linux-хост, direct — контейнер или тестовый запуск')}
            </span>
          </label>
        </div>
      </div>

      <div className="card form-stack">
        <h2>{t('Установка одной командой')}</h2>
        <p className="muted small" style={{ margin: 0 }}>
          {t('Скачает и установит бинарники и systemd-юниты, выполнит enroll и запустит агент. Нужны root (sudo), curl и Linux x86_64.')}
        </p>
        <CopyBlock label={t('Команда')} command={oneLineCommand} />
      </div>

      <div className="card">
        <details className="install-details">
          <summary>{t('Ссылки на скачивание')}</summary>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t('Файл')}</th>
                  <th>{t('Назначение')}</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {downloads.map((item) => {
                  const url = `${managementUrl}/downloads/${item.file}`
                  return (
                    <tr key={item.file}>
                      <td className="mono">{item.file}</td>
                      <td>{item.desc}</td>
                      <td className="actions actions-compact">
                        <a className="btn btn-sm" href={url} target="_blank" rel="noreferrer">
                          {t('Скачать')}
                        </a>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </details>

        <details className="install-details">
          <summary>{t('Ручная установка')}</summary>
          <ol className="install-steps">
            <li>
              <strong>{t('Скачать бинарники')}</strong>
              <CopyBlock
                label={t('Шаг 1')}
                command={`mkdir -p /tmp/nebula-install && cd /tmp/nebula-install
curl -fsSLO ${managementUrl}/downloads/nebula
curl -fsSLO ${managementUrl}/downloads/nebula-cert
curl -fsSLO ${managementUrl}/downloads/nebula-agent`}
              />
            </li>
            <li>
              <strong>{t('Установить бинарники')}</strong>
              <CopyBlock
                label={t('Шаг 2')}
                command={`sudo install -Dm755 nebula /usr/local/bin/nebula
sudo install -Dm755 nebula-cert /usr/local/bin/nebula-cert
sudo install -Dm755 nebula-agent /usr/local/bin/nebula-agent`}
              />
            </li>
            <li>
              <strong>{t('Установить systemd-юниты')}</strong>
              <CopyBlock
                label={t('Шаг 3')}
                command={`curl -fsSL -o nebula.service ${managementUrl}/downloads/nebula.service
curl -fsSL -o nebula-agent.service ${managementUrl}/downloads/nebula-agent.service
sudo install -Dm644 nebula.service nebula-agent.service /etc/systemd/system/
sudo systemctl daemon-reload`}
              />
            </li>
            <li>
              <strong>{t('Привязать агент (enroll)')}</strong>
              <CopyBlock label={t('Шаг 4')} command={manualEnroll} />
            </li>
            <li>
              <strong>{t('Запустить агент')}</strong>
              <CopyBlock
                label={t('Шаг 5')}
                command={`sudo systemctl enable --now nebula-agent
# проверить
sudo systemctl status nebula-agent nebula
ip addr show nebula0`}
              />
            </li>
          </ol>
        </details>

        <details className="install-details">
          <summary>{t('Требования и заметки')}</summary>
          <ul className="simple-list" style={{ marginTop: 10 }}>
            <li>{t('Linux x86_64, root-доступ, установленный curl.')}</li>
            <li>
              {t(
                'Нужен `/dev/net/tun`. В LXC пробросьте его с хоста LXC (`lxc.cgroup2.devices.allow: c 10:200 rwm` и bind-mount `/dev/net/tun`).',
              )}
            </li>
            <li>
              {t(
                "Для lighthouse на хосте должен быть открыт UDP-порт 4242, а control plane — доступен с peer'а по указанному URL.",
              )}
            </li>
            <li>
              {t(
                'После запуска агент сам подтянет конфигурацию и сертификат; статус виден в разделе',
              )}{' '}
              <Link to="/peers">{t("Peer'ы")}</Link>.
            </li>
          </ul>
        </details>
      </div>
    </div>
  )
}
