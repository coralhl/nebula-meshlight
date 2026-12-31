import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useOutletContext } from 'react-router-dom'
import { api } from '../api'
import type { LayoutContext } from '../layout'
import { ErrorBox, Loading, NoNetwork, useAsync } from '../components/ui'
import { useI18n } from '../i18n'

type PlatformKey = 'linux-amd64' | 'linux-arm64' | 'windows-amd64'

interface PlatformArtifact {
  os: string
  arch: string
  filename: string
  sha256: string
  size: number
  download_url: string
}

interface WindowsBundleInfo {
  available: boolean
  version: string
  download_url: string
  sha256: string
  size: number
}

interface InstallReleaseInfo {
  version: string
  published_at: string | null
  platforms: PlatformArtifact[]
  windows_bundle: WindowsBundleInfo | null
}

interface InstallPlatformsData {
  legacy_linux_amd64: {
    available: boolean
    missing: string[]
  }
  releases: InstallReleaseInfo[]
}

function shQuote(value: string): string {
  return `'${value.replace(/'/g, "'\\''")}'`
}

function psQuote(value: string): string {
  return `'${value.replace(/'/g, "''")}'`
}

function hasPlatformArtifact(
  release: InstallReleaseInfo,
  os: string,
  arch: string,
): boolean {
  return release.platforms.some((p) => p.os === os && p.arch === arch)
}

function findPlatformArtifact(
  release: InstallReleaseInfo | undefined,
  os: string,
  arch: string,
): PlatformArtifact | undefined {
  return release?.platforms.find((p) => p.os === os && p.arch === arch)
}

function buildSignedLinuxCommand(opts: {
  baseUrl: string
  managementUrl: string
  setupKey: string
  peerName: string
  hostname: string
  serviceMode: 'systemd' | 'direct'
  artifact: PlatformArtifact
  legacyMissing: string[]
}): string {
  const { artifact, legacyMissing, baseUrl } = opts
  const artifactUrl = `${baseUrl}${artifact.download_url}`
  const lines = [
    '(',
    '  set -euo pipefail',
    '  TMP="$(mktemp -d)"',
    `  trap 'rm -rf "$TMP"' EXIT`,
    '  cd "$TMP"',
    `  curl -fsSL ${shQuote(artifactUrl)} -o nebula-agent`,
    `  printf '%s  %s\\n' ${shQuote(artifact.sha256)} ${shQuote('nebula-agent')} | sha256sum -c -`,
    '  sudo install -Dm755 nebula-agent /usr/local/bin/nebula-agent',
  ]

  const agentUnitOk = !legacyMissing.includes('nebula-agent.service')
  const nebulaUnitOk = !legacyMissing.includes('nebula.service')
  if (agentUnitOk) {
    lines.push(
      `  curl -fsSL ${shQuote(`${baseUrl}/downloads/nebula-agent.service`)} -o nebula-agent.service`,
    )
  }
  if (nebulaUnitOk) {
    lines.push(
      `  curl -fsSL ${shQuote(`${baseUrl}/downloads/nebula.service`)} -o nebula.service`,
    )
  }
  if (agentUnitOk && nebulaUnitOk) {
    lines.push(
      '  sudo install -Dm644 nebula.service nebula-agent.service /etc/systemd/system/',
    )
  } else if (agentUnitOk) {
    lines.push('  sudo install -Dm644 nebula-agent.service /etc/systemd/system/')
  } else if (nebulaUnitOk) {
    lines.push('  sudo install -Dm644 nebula.service /etc/systemd/system/')
  }
  lines.push('  sudo systemctl daemon-reload')

  lines.push(
    '  NEBULA_BIN="$(command -v nebula || true)"',
    '  if [ -z "$NEBULA_BIN" ] && [ -x /usr/local/bin/nebula ]; then NEBULA_BIN=/usr/local/bin/nebula; fi',
    '  NEBULA_CERT_BIN="$(command -v nebula-cert || true)"',
    '  if [ -z "$NEBULA_CERT_BIN" ] && [ -x /usr/local/bin/nebula-cert ]; then NEBULA_CERT_BIN=/usr/local/bin/nebula-cert; fi',
    '  if [ -z "$NEBULA_BIN" ] || [ -z "$NEBULA_CERT_BIN" ]; then',
    '    echo "nebula and nebula-cert must be installed on this host first" >&2',
    '    exit 1',
    '  fi',
    '  sudo /usr/local/bin/nebula-agent enroll \\',
    `    --management ${shQuote(opts.managementUrl)} \\`,
    `    --setup-key ${shQuote(opts.setupKey)} \\`,
    `    --name ${shQuote(opts.peerName)} \\`,
  )
  if (opts.hostname) {
    lines.push(`    --hostname ${shQuote(opts.hostname)} \\`)
  }
  lines.push(
    '    --nebula-bin "$NEBULA_BIN" \\',
    '    --nebula-cert-bin "$NEBULA_CERT_BIN" \\',
    `    --service-mode ${shQuote(opts.serviceMode)}`,
    '  sudo systemctl enable --now nebula-agent',
    ')',
  )
  return lines.join('\n')
}

function buildWindowsCommand(opts: {
  baseUrl: string
  version: string
  sha256: string
  managementUrl: string
  setupKey: string
  peerName: string
  hostname: string
}): string {
  const zipName = `nebula-meshlight-${opts.version}.zip`
  const dirName = `nebula-meshlight-${opts.version}`
  const bundleUrl = `${opts.baseUrl}/downloads/windows-bundle/${opts.version}`
  const runInstaller =
    `& (Join-Path $dir 'install.ps1') -Management ${psQuote(opts.managementUrl)} ` +
    `-SetupKey ${psQuote(opts.setupKey)} -Name ${psQuote(opts.peerName)}` +
    (opts.hostname ? ` -Hostname ${psQuote(opts.hostname)}` : '')
  return [
    "$ErrorActionPreference = 'Stop'",
    `$zip = Join-Path $env:TEMP ${psQuote(zipName)}`,
    `$dir = Join-Path $env:TEMP ${psQuote(dirName)}`,
    `Invoke-WebRequest -UseBasicParsing -Uri ${psQuote(bundleUrl)} -OutFile $zip`,
    `if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLowerInvariant() -ne ${psQuote(opts.sha256)}) { throw 'SHA-256 mismatch' }`,
    'if (Test-Path $dir) { Remove-Item -Recurse -Force $dir }; Expand-Archive -Path $zip -DestinationPath $dir -Force',
    runInstaller,
  ].join('\n')
}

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
  const {
    data: platformsData,
    error: platformsError,
    loading: platformsLoading,
  } = useAsync<InstallPlatformsData>(
    () =>
      fetch('/install/platforms').then((r) => {
        if (!r.ok) throw new Error('HTTP ' + r.status)
        return r.json()
      }),
    [],
  )
  const [setupKey, setSetupKey] = useState('')
  const [peerName, setPeerName] = useState('')
  const [hostname, setHostname] = useState('')
  const [serviceMode, setServiceMode] = useState<'systemd' | 'direct'>('systemd')
  const [prefilled, setPrefilled] = useState(false)
  const [platform, setPlatform] = useState<PlatformKey>('linux-amd64')
  const [arm64Version, setArm64Version] = useState('')
  const [amd64Version, setAmd64Version] = useState('')
  const [windowsVersion, setWindowsVersion] = useState('')

  useEffect(() => {
    const state = location.state as { setupKey?: string; peerName?: string } | null
    if (!state) return
    if (state.setupKey) setSetupKey(state.setupKey)
    if (state.peerName) setPeerName(state.peerName)
    setPrefilled(true)
    navigate(location.pathname, { replace: true, state: null })
  }, [location.state, location.pathname, navigate])

  const releases = platformsData?.releases ?? []
  const arm64Releases = releases.filter((r) => hasPlatformArtifact(r, 'linux', 'arm64'))
  const amd64Releases = releases.filter((r) => hasPlatformArtifact(r, 'linux', 'amd64'))
  const windowsReleases = releases.filter((r) => r.windows_bundle !== null)
  const hasArm64 = arm64Releases.length > 0
  const hasWindows = windowsReleases.length > 0

  useEffect(() => {
    if (platform === 'linux-arm64' && !hasArm64) setPlatform('linux-amd64')
    if (platform === 'windows-amd64' && !hasWindows) setPlatform('linux-amd64')
  }, [platform, hasArm64, hasWindows])

  if (!network) return <NoNetwork />

  const selectedPlatform: PlatformKey =
    (platform === 'linux-arm64' && !hasArm64) ||
    (platform === 'windows-amd64' && !hasWindows)
      ? 'linux-amd64'
      : platform

  const legacyAvailable = platformsData
    ? platformsData.legacy_linux_amd64.available
    : true
  const legacyMissing = platformsData?.legacy_linux_amd64.missing ?? []
  const missingUnits = legacyMissing.filter(
    (name) => name === 'nebula.service' || name === 'nebula-agent.service',
  )

  const selectedArm64Release =
    arm64Releases.find((r) => r.version === arm64Version) ?? arm64Releases[0]
  const selectedArm64Artifact = findPlatformArtifact(
    selectedArm64Release,
    'linux',
    'arm64',
  )

  const selectedAmd64Release =
    amd64Releases.find((r) => r.version === amd64Version) ?? amd64Releases[0]
  const selectedAmd64Artifact = findPlatformArtifact(
    selectedAmd64Release,
    'linux',
    'amd64',
  )

  const selectedWindowsRelease =
    windowsReleases.find((r) => r.version === windowsVersion) ?? windowsReleases[0]
  const selectedWindowsBundle = selectedWindowsRelease?.windows_bundle ?? null

  const origin = window.location.origin
  const managementUrl = settings?.external_url || origin
  const baseUrl = managementUrl.replace(/\/+$/, '')
  const keyValue = setupKey.trim() || '<setup-key>'
  const nameValue = peerName.trim() || '<peer-name>'
  const hostnameValue = hostname.trim()
  const hostnameFlag = hostnameValue
    ? ` \\\n  --hostname ${shQuote(hostnameValue)}`
    : ''
  const modeFlag = serviceMode === 'direct' ? ' \\\n  --service-mode direct' : ''

  const oneLineCommand =
    `curl -fsSL ${shQuote(`${baseUrl}/install.sh`)} | sudo bash -s -- \\\n` +
    `  --management ${shQuote(managementUrl)} \\\n` +
    `  --setup-key ${shQuote(keyValue)} \\\n` +
    `  --name ${shQuote(nameValue)}${hostnameFlag}${modeFlag}`

  const manualEnroll =
    `sudo nebula-agent enroll \\\n` +
    `  --management ${shQuote(managementUrl)} \\\n` +
    `  --setup-key ${shQuote(keyValue)} \\\n` +
    `  --name ${shQuote(nameValue)}${hostnameFlag}${modeFlag}`

  const downloads = [
    { file: 'nebula-agent', desc: t('агент управления peer') },
    { file: 'nebula', desc: t('демон Nebula') },
    { file: 'nebula-cert', desc: t('утилита сертификатов') },
    { file: 'nebula.service', desc: t('systemd unit демона') },
    { file: 'nebula-agent.service', desc: t('systemd unit агента') },
  ]

  const renderSignedLinuxCard = (opts: {
    archLabel: string
    archValue: string
    candidateReleases: InstallReleaseInfo[]
    selectedRelease: InstallReleaseInfo | undefined
    selectedArtifact: PlatformArtifact | undefined
    onVersionChange: (value: string) => void
    warningText: string
  }) => {
    if (!opts.selectedRelease || !opts.selectedArtifact) return null
    const command = buildSignedLinuxCommand({
      baseUrl,
      managementUrl,
      setupKey: keyValue,
      peerName: nameValue,
      hostname: hostnameValue,
      serviceMode,
      artifact: opts.selectedArtifact,
      legacyMissing,
    })
    return (
      <div className="card form-stack">
        <h2>{t('Установка подписанного бинарника агента')}</h2>
        <div className="form-grid" style={{ maxWidth: 420 }}>
          <label>
            {t('Релиз агента')}
            <select
              value={opts.selectedRelease.version}
              onChange={(e) => opts.onVersionChange(e.target.value)}
            >
              {opts.candidateReleases.map((item) => (
                <option key={item.version} value={item.version}>
                  {item.version}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="warn-box">{opts.warningText}</div>
        {missingUnits.length > 0 ? (
          <div className="warn-box">
            {t('На сервере отсутствуют systemd-юниты: {files}. Добавьте их в /etc/systemd/system/ вручную перед запуском.', {
              files: missingUnits.join(', '),
            })}
          </div>
        ) : null}
        <p className="muted small" style={{ margin: 0 }}>
          {t('Выполните на целевом хосте с Linux {arch} и правами sudo. Блок работает в отдельной подоболочке, проверяет SHA-256 из манифеста релиза и не трогает настройки текущей оболочки.', {
            arch: opts.archValue,
          })}
        </p>
        <CopyBlock label={t('Команда')} command={command} />
        <p className="muted small" style={{ margin: 0 }}>
          <a
            href={`${baseUrl}${opts.selectedArtifact.download_url}`}
            target="_blank"
            rel="noreferrer"
          >
            {t('Скачать бинарник релиза')}
          </a>{' '}
          ({opts.archLabel}) · SHA-256:{' '}
          <span className="mono">{opts.selectedArtifact.sha256}</span> ·{' '}
          <Link to="/updates">{t('Обновления')}</Link>
        </p>
      </div>
    )
  }

  const renderLinuxAmd64Legacy = () => (
    <>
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
                  const url = `${baseUrl}/downloads/${item.file}`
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
curl -fsSLO ${shQuote(`${baseUrl}/downloads/nebula`)}
curl -fsSLO ${shQuote(`${baseUrl}/downloads/nebula-cert`)}
curl -fsSLO ${shQuote(`${baseUrl}/downloads/nebula-agent`)}`}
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
                command={`curl -fsSL -o nebula.service ${shQuote(`${baseUrl}/downloads/nebula.service`)}
curl -fsSL -o nebula-agent.service ${shQuote(`${baseUrl}/downloads/nebula-agent.service`)}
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
    </>
  )

  const renderArm64 = () =>
    selectedArm64Release && selectedArm64Artifact
      ? renderSignedLinuxCard({
          archLabel: 'Linux ARM64 (arm64)',
          archValue: 'arm64',
          candidateReleases: arm64Releases,
          selectedRelease: selectedArm64Release,
          selectedArtifact: selectedArm64Artifact,
          onVersionChange: setArm64Version,
          warningText: t(
            'Автоматическая команда install.sh поддерживает только Linux amd64. Для arm64 ниже ставится подписанный бинарник агента из релиза {version}; пакет Nebula (nebula и nebula-cert) должен быть уже установлен на хосте.',
            { version: selectedArm64Release.version },
          ),
        })
      : null

  const renderLegacyMissingAmd64 = () => (
    <>
      <div className="card form-stack">
        <h2>{t('Установка на Linux x86_64')}</h2>
        <div className="warn-box">
          {t('На сервере отсутствуют файлы пакета Linux amd64: {files}. Стандартная команда install.sh и скачивание полного пакета недоступны.', {
            files: legacyMissing.join(', '),
          })}
        </div>
      </div>
      {selectedAmd64Release && selectedAmd64Artifact
        ? renderSignedLinuxCard({
            archLabel: 'Linux x86_64 (amd64)',
            archValue: 'amd64',
            candidateReleases: amd64Releases,
            selectedRelease: selectedAmd64Release,
            selectedArtifact: selectedAmd64Artifact,
            onVersionChange: setAmd64Version,
            warningText: t(
              'Ставится подписанный бинарник агента для linux/amd64 из релиза {version}; пакет Nebula (nebula и nebula-cert) должен быть уже установлен на хосте.',
              { version: selectedAmd64Release.version },
            ),
          })
        : null}
      {!selectedAmd64Artifact ? (
        <div className="card form-stack">
          <div className="notice-box">
            {t('Подписанного бинарника агента для linux/amd64 в релизах нет. Проверьте каталог релизов в разделе')}{' '}
            <Link to="/updates">{t('Обновления')}</Link>.
          </div>
        </div>
      ) : null}
    </>
  )

  const renderWindows = () => {
    if (!selectedWindowsRelease || !selectedWindowsBundle) return null
    const command = buildWindowsCommand({
      baseUrl,
      version: selectedWindowsRelease.version,
      sha256: selectedWindowsBundle.sha256,
      managementUrl,
      setupKey: keyValue,
      peerName: nameValue,
      hostname: hostnameValue,
    })
    return (
      <div className="card form-stack">
        <h2>{t('Установка на Windows x86_64')}</h2>
        <div className="form-grid" style={{ maxWidth: 420 }}>
          <label>
            {t('Релиз агента')}
            <select
              value={selectedWindowsRelease.version}
              onChange={(e) => setWindowsVersion(e.target.value)}
            >
              {windowsReleases.map((item) => (
                <option key={item.version} value={item.version}>
                  {item.version}
                </option>
              ))}
            </select>
          </label>
        </div>
        <p className="muted small" style={{ margin: 0 }}>
          {t('Пакет релиза включает nebula-agent.exe, GUI, nebula.exe, nebula-cert.exe, WinTUN и install.ps1. Подходит только для Windows x86_64.')}
        </p>
        <ol className="install-steps">
          <li>{t('Откройте PowerShell через «Запуск от имени администратора» на целевом хосте Windows x86_64.')}</li>
          <li>
            {t('Скрипт ниже скачивает zip-пакет релиза {version} с сервера NML, проверяет его контрольную сумму SHA-256 и распаковывает во временную папку.', {
              version: selectedWindowsRelease.version,
            })}
          </li>
          <li>{t('Затем запускается install.ps1: он устанавливает Nebula, WinTUN, агент и GUI, выполняет enroll и регистрирует службу Windows NebulaMeshlightAgent.')}</li>
          <li>{t('Если политика выполнения блокирует install.ps1, выполните перед этим в этом же окне: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass')}</li>
        </ol>
        <CopyBlock label={t('Команда')} command={command} />
        <p className="muted small" style={{ margin: 0 }}>
          <a
            href={`${baseUrl}${selectedWindowsBundle.download_url}`}
            target="_blank"
            rel="noreferrer"
          >
            {t('Скачать zip-пакет')}
          </a>{' '}
          · SHA-256: <span className="mono">{selectedWindowsBundle.sha256}</span> ·{' '}
          <Link to="/updates">{t('Обновления')}</Link>
        </p>
      </div>
    )
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{t("Установка peer'ов")}</h1>
          <p className="muted">
            {t('Подключение хоста к сети {name}: {platforms}', {
              name: network.name,
              platforms: [
                'Linux x86_64',
                ...(hasArm64 ? ['Linux ARM64'] : []),
                ...(hasWindows ? ['Windows x86_64'] : []),
              ].join(', '),
            })}
          </p>
        </div>
      </div>
      <ErrorBox error={error} />
      <ErrorBox error={platformsError} />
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
        <div className="form-grid form-grid-dense">
          <label title={t('Платформа установки')}>
            {t('Платформа')}
            <select
              value={selectedPlatform}
              onChange={(e) => setPlatform(e.target.value as PlatformKey)}
            >
              <option value="linux-amd64">Linux x86_64 (amd64)</option>
              {hasArm64 ? (
                <option value="linux-arm64">Linux ARM64 (arm64)</option>
              ) : null}
              {hasWindows ? (
                <option value="windows-amd64">Windows x86_64 (amd64)</option>
              ) : null}
            </select>
            <span
              className="field-hint"
              title={t('Варианты ARM64 и Windows показываются только при наличии файлов релиза на сервере.')}
            >
              {platformsLoading
                ? t('Проверяем доступные файлы релизов на сервере...')
                : t('ARM64 и Windows — только если их файлы есть на сервере.')}
            </span>
          </label>
          <label title={t('Ключ установки (setup key)')}>
            {t('Ключ установки')}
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
          <label title={t('Hostname (опционально)')}>
            {t('Hostname')}
            <input
              value={hostname}
              onChange={(e) => setHostname(e.target.value)}
              placeholder="laptop-1"
            />
          </label>
          {selectedPlatform !== 'windows-amd64' ? (
            <label>
              {t('Режим сервиса')}
              <select
                value={serviceMode}
                onChange={(e) =>
                  setServiceMode(e.target.value as 'systemd' | 'direct')
                }
              >
                <option value="systemd">systemd</option>
                <option value="direct">direct</option>
              </select>
              <span className="field-hint">
                {t('systemd — обычный Linux-хост, direct — контейнер или тестовый запуск')}
              </span>
            </label>
          ) : null}
        </div>
      </div>

      {selectedPlatform === 'linux-amd64'
        ? legacyAvailable
          ? renderLinuxAmd64Legacy()
          : renderLegacyMissingAmd64()
        : null}
      {selectedPlatform === 'linux-arm64' ? renderArm64() : null}
      {selectedPlatform === 'windows-amd64' ? renderWindows() : null}
    </div>
  )
}
