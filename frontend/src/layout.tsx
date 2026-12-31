import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { api } from './api'
import { useAuth } from './auth'
import { LanguageSwitch, useI18n } from './i18n'
import type { Network } from './types'

export interface LayoutContext {
  networks: Network[]
  network: Network | null
  selectNetwork: (id: number) => void
  reloadNetworks: () => Promise<void>
}

type IconName =
  | 'overview'
  | 'map'
  | 'peers'
  | 'certificates'
  | 'keys'
  | 'install'
  | 'groups'
  | 'policies'
  | 'resources'
  | 'routes'
  | 'dns'
  | 'networks'
  | 'ca'
  | 'updates'
  | 'settings'
  | 'audit'
  | 'wizard'
  | 'sun'
  | 'moon'
  | 'logout'

const iconPaths: Record<IconName, ReactNode> = {
  overview: (
    <>
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </>
  ),
  map: (
    <>
      <circle cx="5" cy="6" r="2" />
      <circle cx="19" cy="6" r="2" />
      <circle cx="12" cy="18" r="2" />
      <path d="M7 6h10M6.5 7.6l4.5 8.8M17.5 7.6 13 16.4" />
    </>
  ),
  peers: (
    <>
      <rect x="3" y="4" width="18" height="12" rx="2" />
      <path d="M8 20h8M12 16v4" />
    </>
  ),
  certificates: (
    <>
      <path d="M12 3l7 3v5c0 4.5-3 7.5-7 10-4-2.5-7-5.5-7-10V6z" />
      <path d="m9 12 2 2 4-4" />
    </>
  ),
  keys: (
    <>
      <circle cx="8" cy="15" r="4" />
      <path d="M10.8 12.2 20 3M16 7l3 3M13 10l2 2" />
    </>
  ),
  install: (
    <>
      <path d="M12 3v12M7 10l5 5 5-5M4 21h16" />
    </>
  ),
  groups: (
    <>
      <circle cx="9" cy="8" r="3" />
      <path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6" />
      <path d="M16 5.5a3 3 0 0 1 0 5.8M17 14c2.3.7 4 2.9 4 5.5" />
    </>
  ),
  policies: (
    <>
      <rect x="4" y="10" width="16" height="10" rx="2" />
      <path d="M8 10V7a4 4 0 0 1 8 0v3" />
    </>
  ),
  resources: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18M12 3c3 3.5 3 14 0 18M12 3c-3 3.5-3 14 0 18" />
    </>
  ),
  routes: (
    <>
      <path d="M4 12h12M12 6l6 6-6 6M20 4v16" />
    </>
  ),
  dns: (
    <>
      <rect x="3" y="4" width="18" height="6" rx="2" />
      <rect x="3" y="14" width="18" height="6" rx="2" />
      <path d="M7 7h.01M7 17h.01" />
    </>
  ),
  networks: (
    <>
      <path d="m12 3 9 5-9 5-9-5z" />
      <path d="m3 13 9 5 9-5" />
    </>
  ),
  ca: (
    <>
      <path d="M12 3l7 3v5c0 4.5-3 7.5-7 10-4-2.5-7-5.5-7-10V6z" />
      <path d="M12 8v8M8 12h8" />
    </>
  ),
  updates: (
    <>
      <path d="M20 11a8 8 0 0 0-14.5-4M4 5v4h4M4 13a8 8 0 0 0 14.5 4M20 19v-4h-4" />
    </>
  ),
  settings: (
    <>
      <path d="M4 6h10M18 6h2M4 12h2M10 12h10M4 18h10M18 18h2" />
      <circle cx="16" cy="6" r="2" />
      <circle cx="8" cy="12" r="2" />
      <circle cx="16" cy="18" r="2" />
    </>
  ),
  audit: (
    <>
      <path d="M8 6h12M8 12h12M8 18h12" />
      <circle cx="4" cy="6" r="1" />
      <circle cx="4" cy="12" r="1" />
      <circle cx="4" cy="18" r="1" />
    </>
  ),
  wizard: (
    <>
      <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z" />
      <path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z" />
    </>
  ),
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
    </>
  ),
  moon: (
    <>
      <path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z" />
    </>
  ),
  logout: (
    <>
      <path d="M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5" />
      <path d="M15 8l4 4-4 4M19 12H9" />
    </>
  ),
}

function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg
      className="nav-icon"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {iconPaths[name]}
    </svg>
  )
}

interface NavItem {
  to: string
  label: string
  icon: IconName
  end?: boolean
}

const navGroups: { title: string; adminOnly?: boolean; items: NavItem[] }[] = [
  {
    title: 'Обзор',
    items: [
      { to: '/', label: 'Обзор', icon: 'overview', end: true },
      { to: '/map', label: 'Карта сети', icon: 'map' },
      { to: '/peers', label: "Peer'ы", icon: 'peers' },
    ],
  },
  {
    title: 'Доступ',
    items: [
      { to: '/setup-keys', label: 'Ключи установки', icon: 'keys' },
      { to: '/install', label: 'Установка', icon: 'install' },
      { to: '/certificates', label: 'Сертификаты', icon: 'certificates' },
      { to: '/groups', label: 'Группы', icon: 'groups' },
      { to: '/policies', label: 'Политики', icon: 'policies' },
      { to: '/resources', label: 'Ресурсы', icon: 'resources' },
      { to: '/routes', label: 'Exit-узлы', icon: 'routes' },
      { to: '/dns', label: 'DNS', icon: 'dns' },
    ],
  },
  {
    title: 'Инфраструктура',
    adminOnly: true,
    items: [
      { to: '/networks', label: 'Сети', icon: 'networks' },
      { to: '/cas', label: 'CA', icon: 'ca' },
      { to: '/updates', label: 'Обновления', icon: 'updates' },
      { to: '/settings', label: 'Настройки', icon: 'settings' },
      { to: '/audit', label: 'Журнал', icon: 'audit' },
      { to: '/setup', label: 'Мастер настройки', icon: 'wizard' },
    ],
  },
  {
    title: 'Администрирование',
    adminOnly: true,
    items: [
      { to: '/users', label: 'Пользователи', icon: 'groups' },
      { to: '/invitations', label: 'Приглашения', icon: 'keys' },
      { to: '/backup', label: 'Бэкап', icon: 'ca' },
    ],
  },
]

const THEME_KEY = 'nebula_theme'
const COLLAPSED_KEY = 'nebula_nav_collapsed'

function readTheme(): 'light' | 'dark' {
  const saved = localStorage.getItem(THEME_KEY)
  if (saved === 'dark' || saved === 'light') return saved
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

function activeGroupTitle(pathname: string): string | null {
  for (const group of navGroups) {
    for (const item of group.items) {
      if (
        item.end
          ? pathname === item.to
          : pathname === item.to || pathname.startsWith(item.to + '/')
      ) {
        return group.title
      }
    }
  }
  return null
}

function defaultCollapsed(pathname: string): Record<string, boolean> {
  const active = activeGroupTitle(pathname)
  const result: Record<string, boolean> = {}
  for (const group of navGroups) {
    result[group.title] = group.title !== active
  }
  return result
}

function readCollapsed(pathname: string): Record<string, boolean> {
  const defaults = defaultCollapsed(pathname)
  try {
    const raw = localStorage.getItem(COLLAPSED_KEY)
    if (!raw) return defaults
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return defaults
    for (const group of navGroups) {
      if (typeof parsed[group.title] === 'boolean') {
        defaults[group.title] = parsed[group.title]
      }
    }
    return defaults
  } catch {
    return defaults
  }
}

export default function Layout() {
  const { user, logout } = useAuth()
  const { t } = useI18n()
  const location = useLocation()
  const isSystemAdmin = Boolean(user?.is_admin || user?.role === 'system_admin')
  const [networks, setNetworks] = useState<Network[]>([])
  const [networkId, setNetworkId] = useState<number | null>(() => {
    const saved = localStorage.getItem('nebula_network')
    return saved ? Number(saved) : null
  })
  const [theme, setTheme] = useState<'light' | 'dark'>(readTheme)
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>(() =>
    readCollapsed(location.pathname),
  )
  const [mobileNavOpen, setMobileNavOpen] = useState(false)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem(THEME_KEY, theme)
  }, [theme])

  useEffect(() => {
    localStorage.setItem(COLLAPSED_KEY, JSON.stringify(collapsed))
  }, [collapsed])

  useEffect(() => {
    const active = activeGroupTitle(location.pathname)
    if (!active) return
    setCollapsed((prev) => (prev[active] ? { ...prev, [active]: false } : prev))
  }, [location.pathname])

  useEffect(() => {
    setMobileNavOpen(false)
  }, [location.pathname])

  useEffect(() => {
    if (!mobileNavOpen) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMobileNavOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [mobileNavOpen])

  function toggleGroup(title: string) {
    setCollapsed((prev) => ({ ...prev, [title]: !prev[title] }))
  }

  const reloadNetworks = useCallback(async () => {
    const page = await api.listNetworks()
    setNetworks(page.items)
    setNetworkId((prev) => {
      if (prev && page.items.some((n) => n.id === prev)) return prev
      return page.items[0]?.id ?? null
    })
  }, [])

  useEffect(() => {
    void reloadNetworks()
  }, [reloadNetworks])

  useEffect(() => {
    if (networkId !== null) localStorage.setItem('nebula_network', String(networkId))
  }, [networkId])

  const network = useMemo(
    () => networks.find((n) => n.id === networkId) ?? null,
    [networks, networkId],
  )

  const initials = (user?.username || '?').slice(0, 2).toUpperCase()

  return (
    <div className="app-shell">
      <header className="mobile-topbar">
        <button
          className="mobile-menu-btn"
          type="button"
          aria-label={t('Меню')}
          aria-expanded={mobileNavOpen}
          onClick={() => setMobileNavOpen((open) => !open)}
        >
          ☰
        </button>
        <div className="brand">
          <img src="/icons/icon-192.png" alt="" className="brand-logo" />
          <span className="brand-copy">
            <strong>Nebula Meshlight</strong>
          </span>
        </div>
      </header>
      {mobileNavOpen ? (
        <div className="sidebar-backdrop" onClick={() => setMobileNavOpen(false)} />
      ) : null}
      <aside className={`sidebar${mobileNavOpen ? ' open' : ''}`}>
        <div className="sidebar-head">
          <div className="brand">
            <img src="/icons/icon-192.png" alt="" className="brand-logo" />
            <span className="brand-copy">
              <strong>Nebula Meshlight</strong>
              <small>Control plane</small>
            </span>
          </div>
        </div>

        <label className="network-picker">
          <span>{t('Сеть')}</span>
          <select
            value={networkId ?? ''}
            onChange={(e) => setNetworkId(e.target.value ? Number(e.target.value) : null)}
          >
            {networks.length === 0 ? <option value="">{t('Нет сетей')}</option> : null}
            {networks.map((n) => (
              <option key={n.id} value={n.id}>
                {n.name} ({n.cidr})
              </option>
            ))}
          </select>
        </label>

        <nav className="nav">
          {navGroups
            .filter((group) => !group.adminOnly || isSystemAdmin)
            .map((group) => {
            const isCollapsed = Boolean(collapsed[group.title])
            return (
              <div className={isCollapsed ? 'nav-group collapsed' : 'nav-group'} key={group.title}>
                <button
                  className="nav-group-toggle"
                  type="button"
                  onClick={() => toggleGroup(group.title)}
                  aria-expanded={!isCollapsed}
                  title={
                    isCollapsed
                      ? t('Развернуть «{group}»', { group: t(group.title) })
                      : t('Свернуть «{group}»', { group: t(group.title) })
                  }
                >
                  <span className="nav-group-title">{t(group.title)}</span>
                  <svg
                    className="nav-chevron"
                    width="14"
                    height="14"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="m6 9 6 6 6-6" />
                  </svg>
                </button>
                <div className="nav-group-items">
                  {group.items.map((item) => (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.end}
                      onClick={() => setMobileNavOpen(false)}
                      className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}
                    >
                      <Icon name={item.icon} />
                      <span>{t(item.label)}</span>
                    </NavLink>
                  ))}
                </div>
              </div>
            )
          })}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-settings-row">
            <button
              className="theme-toggle"
              type="button"
              onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
              title={theme === 'dark' ? t('Светлая тема') : t('Тёмная тема')}
            >
              <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={16} />
              <span>{theme === 'dark' ? t('Светлая тема') : t('Тёмная тема')}</span>
            </button>
            <LanguageSwitch />
          </div>
          <div className="user-chip">
            <span className="avatar">{initials}</span>
            <span className="user-name" title={user?.username}>
              {user?.username}
            </span>
            <NavLink
              to="/security"
              className={({ isActive }) =>
                `logout-btn sidebar-icon-link${isActive ? ' active' : ''}`
              }
              title={t('Безопасность')}
              aria-label={t('Безопасность')}
            >
              <Icon name="certificates" size={16} />
            </NavLink>
            <button
              className="logout-btn"
              onClick={logout}
              title={t('Выйти')}
              aria-label={t('Выйти')}
            >
              <Icon name="logout" size={16} />
            </button>
          </div>
        </div>
      </aside>
      <main className="content">
        <Outlet
          context={{ networks, network, selectNetwork: setNetworkId, reloadNetworks } satisfies LayoutContext}
        />
      </main>
    </div>
  )
}
