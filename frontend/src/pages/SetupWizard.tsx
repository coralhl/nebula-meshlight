import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import type { CA, Network, Peer, SetupKeySecret, SetupStatus, SystemSettings, User } from '../types'
import { ErrorBox, Loading } from '../components/ui'
import { LanguageSwitch, useI18n } from '../i18n'

export default function SetupWizard() {
  const { user, loading: authLoading, login } = useAuth()
  const { t } = useI18n()
  const navigate = useNavigate()
  const steps = [
    { id: 0, title: t('Администратор') },
    { id: 1, title: t('Центр сертификации (CA)') },
    { id: 2, title: t('Сеть') },
    { id: 3, title: 'Lighthouse' },
    { id: 4, title: t('Настройки') },
    { id: 5, title: t('Готово') },
  ]
  const [status, setStatus] = useState<SetupStatus | null>(null)
  const [statusError, setStatusError] = useState<unknown>(null)
  const [step, setStep] = useState(0)
  const [cas, setCas] = useState<CA[]>([])
  const [networks, setNetworks] = useState<Network[]>([])
  const [selectedNetworkId, setSelectedNetworkId] = useState<number | null>(null)
  const [peers, setPeers] = useState<Peer[]>([])
  const [settings, setSettings] = useState<SystemSettings | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const loadStatus = useCallback(async () => {
    try {
      const s = await api.setupStatus()
      setStatus(s)
      setStatusError(null)
      return s
    } catch (err) {
      setStatusError(err)
      return null
    }
  }, [])

  const loadAdminData = useCallback(async () => {
    if (!user?.is_admin) return
    try {
      const [caPage, netPage] = await Promise.all([api.listCas(), api.listNetworks()])
      setCas(caPage.items)
      setNetworks(netPage.items)
      setSelectedNetworkId((prev) =>
        prev && netPage.items.some((n) => n.id === prev) ? prev : netPage.items[0]?.id ?? null,
      )
    } catch {
      // errors are shown when the step action is used
    }
  }, [user])

  useEffect(() => {
    void loadStatus()
  }, [loadStatus])

  useEffect(() => {
    if (user?.is_admin) void loadAdminData()
  }, [user, loadAdminData])

  useEffect(() => {
    if (!user?.is_admin || (step !== 3 && step !== 4)) return
    const networkId = selectedNetworkId
    if (networkId) {
      api
        .listPeers(networkId)
        .then((page) => setPeers(page.items))
        .catch(() => undefined)
    }
    api
      .getSettings()
      .then(setSettings)
      .catch(() => undefined)
  }, [user, step, selectedNetworkId])

  function go(nextStep: number) {
    setError(null)
    setNotice(null)
    setStep(nextStep)
  }

  if (authLoading || (!status && !statusError)) {
    return (
      <div className="centered">
        <Loading text={t('Проверка состояния системы...')} />
      </div>
    )
  }

  if (statusError || !status) {
    return (
      <div className="centered">
        <div className="card login-card">
          <h2>{t('Не удалось получить состояние настройки')}</h2>
          <ErrorBox error={statusError} />
          <button className="btn" onClick={() => void loadStatus()}>
            {t('Повторить')}
          </button>
        </div>
      </div>
    )
  }

  if (status.has_admin && !user) {
    return (
      <SetupGate
        onLoggedIn={async () => {
          await loadStatus()
        }}
      />
    )
  }

  const activeStep = steps.find((s) => s.id === step) ?? steps[0]

  return (
    <div className="wizard-page">
      <div className="wizard-shell">
        <div className="wizard-head">
          <div className="brand brand-large">
            <img src="/icons/icon-192.png" alt="" className="brand-logo" />
            {t('Мастер первичных настроек')}
          </div>
          <LanguageSwitch />
          <button className="btn btn-sm" onClick={() => navigate('/')}>
            {t('Перейти в панель')}
          </button>
        </div>

        <div className="wizard-layout">
          <aside className="wizard-steps card">
            {steps.map((item) => {
              const done =
                (item.id === 0 && status.has_admin) ||
                (item.id === 1 && status.has_ca) ||
                (item.id === 2 && status.has_network) ||
                (item.id === 3 && status.has_lighthouse)
              return (
                <button
                  key={item.id}
                  className={`wizard-step ${step === item.id ? 'active' : ''} ${
                    done ? 'done' : ''
                  }`}
                  onClick={() => go(item.id)}
                >
                  <span className="wizard-step-num">{done ? '✓' : item.id + 1}</span>
                  <span>{item.title}</span>
                </button>
              )
            })}
          </aside>

          <section className="card wizard-card">
            <h2>{activeStep.title}</h2>
            <ErrorBox error={error} />
            {notice ? <div className="notice-box">{notice}</div> : null}

            {step === 0 ? (
              <AdminStep
                status={status}
                user={user}
                onNext={() => go(1)}
                onCreated={async () => {
                  await loadStatus()
                  await loadAdminData()
                  go(1)
                }}
                setError={setError}
              />
            ) : null}

            {step === 1 ? (
              <CaStep
                cas={cas}
                onCreated={async (ca) => {
                  setCas((prev) => [...prev, ca])
                  await loadStatus()
                  setNotice(t('CA {name} создан', { name: ca.name }))
                }}
                onNext={() => go(2)}
                setError={setError}
              />
            ) : null}

            {step === 2 ? (
              <NetworkStep
                cas={cas}
                networks={networks}
                selectedNetworkId={selectedNetworkId}
                onSelect={setSelectedNetworkId}
                onCreated={async (network) => {
                  setNetworks((prev) => [...prev, network])
                  setSelectedNetworkId(network.id)
                  await loadStatus()
                  setNotice(t('Сеть {name} создана', { name: network.name }))
                }}
                onNext={() => go(3)}
                setError={setError}
              />
            ) : null}

            {step === 3 ? (
              <LighthouseStep
                network={networks.find((n) => n.id === selectedNetworkId) ?? null}
                peers={peers}
                settings={settings}
                onRefresh={async () => {
                  if (selectedNetworkId) {
                    const page = await api.listPeers(selectedNetworkId)
                    setPeers(page.items)
                  }
                  await loadStatus()
                }}
                onNext={() => go(4)}
                onSkip={() => go(4)}
                setError={setError}
              />
            ) : null}

            {step === 4 ? (
              <SettingsStep
                settings={settings}
                onSaved={(saved) => setSettings(saved)}
                onNext={() => go(5)}
                onSkip={() => go(5)}
                setError={setError}
                setNotice={setNotice}
              />
            ) : null}

            {step === 5 ? (
              <div className="form-stack">
                <div className={status.setup_complete ? 'notice-box' : 'warn-box'}>
                  {status.setup_complete
                    ? t('Система настроена: администратор, CA, сеть и lighthouse готовы.')
                    : t('Мастер завершён. Некоторые шаги пропущены — их можно выполнить позже в панели.')}
                </div>
                <div className="stat-grid">
                  <div className="stat-card">
                    <div className="stat-value">{status.cas}</div>
                    <div className="stat-label">CA</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-value">{status.networks}</div>
                    <div className="stat-label">{t('Сетей')}</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-value">{status.peers}</div>
                    <div className="stat-label">{t("Peer'ы")}</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-value">{status.lighthouses}</div>
                    <div className="stat-label">{t('Lighthouse-узлы')}</div>
                  </div>
                </div>
                <div className="form-actions">
                  <button className="btn" onClick={() => navigate('/networks')}>
                    {t('Сети')}
                  </button>
                  <button className="btn" onClick={() => navigate('/peers')}>
                    Peers
                  </button>
                  <button className="btn btn-primary" onClick={() => navigate('/')}>
                    {t('Открыть обзор')}
                  </button>
                </div>
              </div>
            ) : null}

            {step > 0 && step < 5 ? (
              <div className="wizard-foot">
                <button className="btn btn-sm" onClick={() => go(step - 1)}>
                  {t('← Назад')}
                </button>
              </div>
            ) : null}
          </section>
        </div>
      </div>
    </div>
  )
}

function SetupGate({ onLoggedIn }: { onLoggedIn: () => Promise<void> }) {
  const { login } = useAuth()
  const { t } = useI18n()
  const [username, setUsername] = useState('admin')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const outcome = await login(username, password)
      if (outcome.mfaRequired) {
        throw new Error(t('Для входа в мастер отключите 2FA или используйте основной вход.'))
      }
      await onLoggedIn()
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="centered login-page">
      <form className="card login-card" onSubmit={onSubmit}>
        <div className="brand brand-large">
          <img src="/icons/icon-192.png" alt="" className="brand-logo" />
          {t('Мастер настройки')}
        </div>
        <p className="muted">
          {t('Система уже инициализирована. Войдите как администратор, чтобы открыть мастер.')}
        </p>
        <ErrorBox error={error} />
        <label>
          {t('Логин')}
          <input value={username} onChange={(e) => setUsername(e.target.value)} required />
        </label>
        <label>
          {t('Пароль')}
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? t('Вход...') : t('Войти')}
        </button>
      </form>
    </div>
  )
}

function AdminStep({
  status,
  user,
  onNext,
  onCreated,
  setError,
}: {
  status: SetupStatus
  user: User | null
  onNext: () => void
  onCreated: () => Promise<void>
  setError: (e: unknown) => void
}) {
  const { login } = useAuth()
  const { t } = useI18n()
  const [username, setUsername] = useState('admin')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [localError, setLocalError] = useState<unknown>(null)

  if (status.has_admin) {
    return (
      <div className="form-stack">
        <p>
          {t('Администратор уже создан')}
          {user ? `: ${user.username}` : ''}.
        </p>
        <div className="form-actions">
          <button className="btn btn-primary" onClick={onNext}>
            {t('Далее')}
          </button>
        </div>
      </div>
    )
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setLocalError(null)
    setError(null)
    if (password !== confirm) {
      setLocalError(new Error(t('Пароли не совпадают')))
      return
    }
    setBusy(true)
    try {
      await api.createFirstAdmin({ username, password })
      await login(username, password)
      await onCreated()
    } catch (err) {
      setLocalError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="form-stack" onSubmit={onSubmit}>
      <p className="muted">{t('Создайте первую учётную запись администратора control plane.')}</p>
      <ErrorBox error={localError} />
      <label>
        {t('Логин')}
        <input value={username} onChange={(e) => setUsername(e.target.value)} required />
      </label>
      <label>
        {t('Пароль (минимум 8 символов)')}
        <input
          type="password"
          minLength={8}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
      </label>
      <label>
        {t('Повторите пароль')}
        <input
          type="password"
          minLength={8}
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          required
        />
      </label>
      <div className="form-actions">
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? t('Создание...') : t('Создать администратора')}
        </button>
      </div>
    </form>
  )
}

function CaStep({
  cas,
  onCreated,
  onNext,
  setError,
}: {
  cas: CA[]
  onCreated: (ca: CA) => Promise<void>
  onNext: () => void
  setError: (e: unknown) => void
}) {
  const { t } = useI18n()
  const [name, setName] = useState('corp-ca')
  const [validDays, setValidDays] = useState('3650')
  const [busy, setBusy] = useState(false)
  const [localError, setLocalError] = useState<unknown>(null)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setLocalError(null)
    setError(null)
    try {
      const ca = await api.createCa({ name, valid_days: Number(validDays) })
      await onCreated(ca)
    } catch (err) {
      setLocalError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="form-stack">
      {cas.length > 0 ? (
        <>
          <div className="notice-box">
            {t('CA уже создан: {names}', { names: cas.map((c) => c.name).join(', ') })}
          </div>
          <div className="form-grid">
            <label>
              {t('Имя нового CA')}
              <input value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label>
              {t('Срок действия, дней')}
              <input
                type="number"
                min={1}
                max={36500}
                value={validDays}
                onChange={(e) => setValidDays(e.target.value)}
              />
            </label>
          </div>
          <form className="form-stack" onSubmit={onSubmit}>
            <ErrorBox error={localError} />
            <div className="form-actions">
              <button className="btn btn-primary" onClick={onNext} type="button">
                {t('Далее')}
              </button>
              <button className="btn" type="submit" disabled={busy}>
                {t('Создать ещё CA')}
              </button>
            </div>
          </form>
        </>
      ) : (
        <form className="form-stack" onSubmit={onSubmit}>
          <p className="muted">
            {t("CA нужен для выпуска сертификатов peer'ов и lighthouse.")}
          </p>
          <ErrorBox error={localError} />
          <label>
            {t('Имя CA')}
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
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy ? t('Создание...') : t('Создать CA')}
            </button>
          </div>
        </form>
      )}
    </div>
  )
}

function NetworkStep({
  cas,
  networks,
  selectedNetworkId,
  onSelect,
  onCreated,
  onNext,
  setError,
}: {
  cas: CA[]
  networks: Network[]
  selectedNetworkId: number | null
  onSelect: (id: number) => void
  onCreated: (network: Network) => Promise<void>
  onNext: () => void
  setError: (e: unknown) => void
}) {
  const { t } = useI18n()
  const [name, setName] = useState('office')
  const [cidr, setCidr] = useState('10.100.0.0/16')
  const [caId, setCaId] = useState(cas[0] ? String(cas[0].id) : '')
  const [dnsDomain, setDnsDomain] = useState('office.nebula')
  const [busy, setBusy] = useState(false)
  const [localError, setLocalError] = useState<unknown>(null)

  useEffect(() => {
    if (cas.length > 0 && !caId) setCaId(String(cas[0].id))
  }, [cas, caId])

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setLocalError(null)
    setError(null)
    try {
      const network = await api.createNetwork({
        name,
        cidr,
        ca_id: Number(caId),
        dns_domain: dnsDomain.trim() || null,
      })
      await onCreated(network)
    } catch (err) {
      setLocalError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="form-stack">
      {networks.length > 0 ? (
        <div className="form-stack">
          <div className="notice-box">{t('Сеть уже создана.')}</div>
          <label>
            {t('Текущая сеть')}
            <select
              value={selectedNetworkId ?? ''}
              onChange={(e) => onSelect(Number(e.target.value))}
            >
              {networks.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.name} ({n.cidr})
                </option>
              ))}
            </select>
          </label>
          <div className="form-actions">
            <button className="btn btn-primary" onClick={onNext}>
              {t('Далее')}
            </button>
          </div>
        </div>
      ) : (
        <form className="form-stack" onSubmit={onSubmit}>
          <p className="muted">{t('Создайте оверлейную сеть Nebula.')}</p>
          <ErrorBox error={localError} />
          <label>
            {t('Имя сети')}
            <input value={name} onChange={(e) => setName(e.target.value)} required />
          </label>
          <label>
            {t('CIDR оверлея')}
            <input
              value={cidr}
              onChange={(e) => setCidr(e.target.value)}
              placeholder="10.100.0.0/16"
              required
            />
          </label>
          <label>
            CA
            <select value={caId} onChange={(e) => setCaId(e.target.value)} required>
              <option value="">{t('— выберите CA —')}</option>
              {cas.map((ca) => (
                <option key={ca.id} value={ca.id}>
                  {ca.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('DNS-домен (опционально)')}
            <input
              value={dnsDomain}
              onChange={(e) => setDnsDomain(e.target.value)}
              placeholder="office.nebula"
            />
          </label>
          <div className="form-actions">
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy ? t('Создание...') : t('Создать сеть')}
            </button>
          </div>
        </form>
      )}
    </div>
  )
}

function LighthouseStep({
  network,
  peers,
  settings,
  onRefresh,
  onNext,
  onSkip,
  setError,
}: {
  network: Network | null
  peers: Peer[]
  settings: SystemSettings | null
  onRefresh: () => Promise<void>
  onNext: () => void
  onSkip: () => void
  setError: (e: unknown) => void
}) {
  const { t } = useI18n()
  const [keyName, setKeyName] = useState('lh1-key')
  const [createdKey, setCreatedKey] = useState<SetupKeySecret | null>(null)
  const [endpoint, setEndpoint] = useState('')
  const [candidateId, setCandidateId] = useState('')
  const [busy, setBusy] = useState(false)
  const [localError, setLocalError] = useState<unknown>(null)
  const [copied, setCopied] = useState(false)

  if (!network) {
    return (
      <div className="form-stack">
        <p className="muted">{t('Сначала создайте сеть на предыдущем шаге.')}</p>
        <div className="form-actions">
          <button className="btn" onClick={onSkip}>
            {t('Пропустить')}
          </button>
        </div>
      </div>
    )
  }

  const lighthouses = peers.filter((p) => p.is_lighthouse && p.status !== 'revoked')
  const candidates = peers.filter((p) => !p.is_lighthouse && p.status !== 'revoked')
  const managementUrl = settings?.external_url || window.location.origin

  async function createKey() {
    setBusy(true)
    setLocalError(null)
    setError(null)
    try {
      const key = await api.createSetupKey(network!.id, { name: keyName })
      setCreatedKey(key)
    } catch (err) {
      setLocalError(err)
    } finally {
      setBusy(false)
    }
  }

  async function assignLighthouse() {
    setLocalError(null)
    setError(null)
    try {
      await onRefresh()
      const page = await api.listPeers(network!.id)
      const freshCandidates = page.items.filter(
        (p) => !p.is_lighthouse && p.status !== 'revoked',
      )
      const chosen =
        freshCandidates.find((p) => String(p.id) === candidateId) ?? freshCandidates[0]
      if (!chosen) {
        setLocalError(
          new Error(t('Peer не найден. Выполните enroll-команду на хосте lighthouse.')),
        )
        return
      }
      if (!endpoint.trim()) {
        setLocalError(new Error(t('Укажите endpoint lighthouse в формате host:port')))
        return
      }
      await api.updatePeer(network!.id, chosen.id, {
        is_lighthouse: true,
        lighthouse_endpoint: endpoint.trim(),
      })
      await onRefresh()
      await api.updateSettings({
        external_url: managementUrl,
      })
      setCreatedKey(null)
      setLocalError(null)
    } catch (err) {
      setLocalError(err)
    }
  }

  async function copyCommand() {
    if (!createdKey) return
    const command = `sudo nebula-agent enroll --management ${managementUrl} --setup-key ${createdKey.key} --name <peer-name>`
    try {
      await navigator.clipboard.writeText(command)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div className="form-stack">
      {lighthouses.length > 0 ? (
        <div className="notice-box">
          {t('Lighthouse уже назначен: {items}', {
            items: lighthouses.map((p) => `${p.name} (${p.lighthouse_endpoint})`).join(', '),
          })}
        </div>
      ) : (
        <p className="muted">
          {t(
            'Lighthouse — всегда доступный peer, через который остальные находят друг друга. Создайте setup key, выполните enroll на хосте lighthouse и назначьте его ниже.',
          )}
        </p>
      )}
      <ErrorBox error={localError} />

      {lighthouses.length === 0 ? (
        <>
          <div className="form-grid">
            <label>
              {t('Имя setup key')}
              <input value={keyName} onChange={(e) => setKeyName(e.target.value)} />
            </label>
            <div className="form-actions" style={{ alignSelf: 'end' }}>
              <button className="btn" onClick={() => void createKey()} disabled={busy}>
                {t('Создать setup key')}
              </button>
            </div>
          </div>
          {createdKey ? (
            <>
              <div className="warn-box">{t('Ключ показывается один раз. Скопируйте его сейчас.')}</div>
              <div className="code-line mono small">{createdKey.key}</div>
              <p className="muted">{t('Команда на хосте lighthouse:')}</p>
              <div className="code-line mono small">
                sudo nebula-agent enroll --management {managementUrl} --setup-key{' '}
                {createdKey.key} --name lh1 --hostname lh1
              </div>
              <div>
                <button className="btn btn-sm" onClick={() => void copyCommand()}>
                  {copied ? t('Скопировано') : t('Скопировать команду')}
                </button>
              </div>
            </>
          ) : null}

          <label>
            {t('Endpoint lighthouse (host:port)')}
            <input
              value={endpoint}
              onChange={(e) => setEndpoint(e.target.value)}
              placeholder="10.11.12.16:4242"
            />
          </label>
          {candidates.length > 0 ? (
            <label>
              {t('Peer для назначения')}
              <select value={candidateId} onChange={(e) => setCandidateId(e.target.value)}>
                <option value="">{t('первый доступный')}</option>
                {candidates.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.ip})
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          <div className="form-actions">
            <button className="btn" onClick={onSkip}>
              {t('Пропустить')}
            </button>
            <button className="btn" onClick={() => void onRefresh()}>
              {t('Обновить список peers')}
            </button>
            <button className="btn btn-primary" onClick={() => void assignLighthouse()}>
              {t('Проверить и назначить lighthouse')}
            </button>
          </div>
        </>
      ) : (
        <div className="form-actions">
          <button className="btn btn-primary" onClick={onNext}>
            {t('Далее')}
          </button>
        </div>
      )}
    </div>
  )
}

function SettingsStep({
  settings,
  onSaved,
  onNext,
  onSkip,
  setError,
  setNotice,
}: {
  settings: SystemSettings | null
  onSaved: (s: SystemSettings) => void
  onNext: () => void
  onSkip: () => void
  setError: (e: unknown) => void
  setNotice: (s: string | null) => void
}) {
  const { t } = useI18n()
  const [externalUrl, setExternalUrl] = useState(settings?.external_url ?? window.location.origin)
  const [ttl, setTtl] = useState(String(settings?.default_setup_key_ttl_hours ?? 24))
  const [poll, setPoll] = useState(String(settings?.agent_poll_interval_seconds ?? 15))
  const [certDays, setCertDays] = useState(String(settings?.peer_cert_valid_days ?? 365))
  const [busy, setBusy] = useState(false)
  const [localError, setLocalError] = useState<unknown>(null)

  useEffect(() => {
    if (!settings) return
    setExternalUrl(settings.external_url ?? window.location.origin)
    setTtl(String(settings.default_setup_key_ttl_hours))
    setPoll(String(settings.agent_poll_interval_seconds))
    setCertDays(String(settings.peer_cert_valid_days))
  }, [settings])

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setLocalError(null)
    setError(null)
    setNotice(null)
    try {
      const saved = await api.updateSettings({
        external_url: externalUrl.trim() || null,
        default_setup_key_ttl_hours: Number(ttl),
        agent_poll_interval_seconds: Number(poll),
        peer_cert_valid_days: Number(certDays),
      })
      onSaved(saved)
      setNotice(t('Настройки сохранены'))
      onNext()
    } catch (err) {
      setLocalError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="form-stack" onSubmit={onSubmit}>
      <p className="muted">
        {t('Эти параметры можно изменить позже в разделе «Настройки».')}
      </p>
      <ErrorBox error={localError} />
      <label>
        {t('Внешний URL control plane')}
        <input
          value={externalUrl}
          onChange={(e) => setExternalUrl(e.target.value)}
          placeholder={window.location.origin}
        />
      </label>
      <label>
        {t('Срок setup key по умолчанию, часов')}
        <input
          type="number"
          min={1}
          max={720}
          value={ttl}
          onChange={(e) => setTtl(e.target.value)}
          required
        />
      </label>
      <label>
        {t('Интервал опроса агента, секунд')}
        <input
          type="number"
          min={1}
          max={3600}
          value={poll}
          onChange={(e) => setPoll(e.target.value)}
          required
        />
      </label>
      <label>
        {t("Срок сертификата peer'а, дней")}
        <input
          type="number"
          min={1}
          max={3650}
          value={certDays}
          onChange={(e) => setCertDays(e.target.value)}
          required
        />
      </label>
      <div className="form-actions">
        <button className="btn" type="button" onClick={onSkip}>
          {t('Пропустить')}
        </button>
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? t('Сохранение...') : t('Сохранить и далее')}
        </button>
      </div>
    </form>
  )
}
