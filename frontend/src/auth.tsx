import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, clearToken, getToken, setToken } from './api'
import type { User } from './types'

export interface LoginOutcome {
  mfaRequired: boolean
  pendingToken: string | null
}

interface AuthContextValue {
  user: User | null
  loading: boolean
  login: (username: string, password: string) => Promise<LoginOutcome>
  verify2fa: (pendingToken: string, code: string) => Promise<void>
  refreshUser: () => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    async function load() {
      if (!getToken()) {
        setLoading(false)
        return
      }
      try {
        const me = await api.me()
        if (!cancelled) setUser(me)
      } catch {
        clearToken()
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    const onExpired = () => setUser(null)
    window.addEventListener('auth-expired', onExpired)
    return () => {
      cancelled = true
      window.removeEventListener('auth-expired', onExpired)
    }
  }, [])

  async function login(username: string, password: string): Promise<LoginOutcome> {
    const result = await api.login(username, password)
    if ('mfa_required' in result && result.mfa_required) {
      return { mfaRequired: true, pendingToken: result.pending_token }
    }
    if (!('access_token' in result)) {
      throw new Error('Unexpected login response')
    }
    setToken(result.access_token)
    try {
      const me = await api.me()
      setUser(me)
      return { mfaRequired: false, pendingToken: null }
    } catch (err) {
      clearToken()
      throw err
    }
  }

  async function verify2fa(pendingToken: string, code: string) {
    const result = await api.verifyTwoFactor(pendingToken, code)
    setToken(result.access_token)
    try {
      const me = await api.me()
      setUser(me)
    } catch (err) {
      clearToken()
      throw err
    }
  }

  async function refreshUser() {
    const me = await api.me()
    setUser(me)
  }

  function logout() {
    clearToken()
    setUser(null)
  }

  return (
    <AuthContext.Provider value={{ user, loading, login, verify2fa, refreshUser, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside AuthProvider')
  return value
}
