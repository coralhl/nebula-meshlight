import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { ApiError } from '../api'
import { currentLocale, useI18n } from '../i18n'

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [loading, setLoading] = useState(true)

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const reload = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const result = await fn()
      setData(result)
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, deps)

  useEffect(() => {
    void reload()
  }, [reload])

  return { data, error, loading, reload, setData }
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null
  const apiError = error instanceof ApiError ? error : null
  const message = apiError ? apiError.message : String(error)
  return (
    <div className="error-box">
      <div>{message}</div>
      {apiError?.fields ? (
        <ul>
          {Object.entries(apiError.fields).map(([field, msg]) => (
            <li key={field}>
              <strong>{field}</strong>: {msg}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  )
}

export function Modal({
  title,
  onClose,
  children,
  wide,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  wide?: boolean
}) {
  const { t } = useI18n()
  const dialogRef = useRef<HTMLDivElement>(null)
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    const dialog = dialogRef.current
    dialog?.focus()
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onCloseRef.current()
        return
      }
      if (event.key !== 'Tab' || !dialog) return
      const focusable = Array.from(
        dialog.querySelectorAll<HTMLElement>(
          'button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) => !element.hasAttribute('disabled'))
      if (focusable.length === 0) {
        event.preventDefault()
        return
      }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      previous?.focus?.()
    }
  }, [])

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div
        ref={dialogRef}
        className={`modal ${wide ? 'modal-wide' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
      >
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label={t('Закрыть')}>
            ×
          </button>
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  )
}

export function Loading({ text }: { text?: string }) {
  const { t } = useI18n()
  return <div className="muted">{text ?? t('Загрузка...')}</div>
}

export function NoNetwork() {
  const { t } = useI18n()
  return (
    <div className="empty-state">
      <h2>{t('Нет выбранной сети')}</h2>
      <p>{t('Создайте сеть и CA в разделах «Сети» и «CA».')}</p>
    </div>
  )
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString(currentLocale())
}

export function groupLabel(groupId: number | null, groups: { id: number; name: string }[]): string {
  if (groupId === null) return 'any'
  return groups.find((g) => g.id === groupId)?.name ?? `#${groupId}`
}

export function presenceLabel(presence: string | null | undefined, t: (key: string) => string): string {
  switch (presence) {
    case 'active':
      return t('активен')
    case 'idle':
      return t('простаивает')
    case 'offline':
      return t('офлайн')
    case 're-enroll':
      return t('требует переустановки')
    default:
      return t('неизвестно')
  }
}

export function roleLabel(role: string | null | undefined, t: (key: string) => string): string {
  switch (role) {
    case 'system_admin':
      return t('Системный администратор')
    case 'network_admin':
      return t('Администратор сети')
    case 'viewer':
      return t('Наблюдатель')
    default:
      return role || '—'
  }
}

export function presenceBadgeClass(presence: string | null | undefined): string {
  if (presence === 'active') return 'badge-ok'
  if (presence === 'idle') return 'badge-warn'
  return 'badge-off'
}

export function agentStateLabel(state: string | null | undefined, t: (key: string) => string): string {
  switch (state) {
    case 'active':
      return t('активен')
    case 'degraded':
      return t('деградация')
    case 'error':
      return t('ошибка')
    case 'idle':
      return t('простаивает')
    case 'offline':
      return t('офлайн')
    case 're-enroll':
      return t('требует переустановки')
    default:
      return t('неизвестно')
  }
}

export function agentStateBadgeClass(state: string | null | undefined): string {
  if (state === 'active') return 'badge-ok'
  if (state === 'degraded' || state === 'idle') return 'badge-warn'
  if (state === 'error') return 'badge-error'
  return 'badge-off'
}

export function hostStateLabel(state: string | null | undefined, t: (key: string) => string): string {
  switch (state) {
    case 'reachable':
      return t('доступен')
    case 'unreachable':
      return t('недоступен')
    default:
      return t('нет данных')
  }
}

export function hostStateBadgeClass(state: string | null | undefined): string {
  if (state === 'reachable') return 'badge-ok'
  if (state === 'unreachable') return 'badge-error'
  return 'badge-off'
}
