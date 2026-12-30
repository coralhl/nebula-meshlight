import { createContext, useCallback, useContext, useState, type FormEvent, type ReactNode } from 'react'
import { api } from './api'
import { useAuth } from './auth'
import { ErrorBox, Modal } from './components/ui'
import { useI18n } from './i18n'

export class StepUpCancelled extends Error {
  constructor() {
    super('Step-up cancelled')
  }
}

interface StepUpContextValue {
  requestStepUp: () => Promise<string>
}

const StepUpContext = createContext<StepUpContextValue | null>(null)

interface PendingStepUp {
  resolve: (token: string) => void
  reject: (error: Error) => void
}

function StepUpDialog({
  pending,
  onDone,
}: {
  pending: PendingStepUp
  onDone: () => void
}) {
  const { user } = useAuth()
  const { t } = useI18n()
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const requiresCode = Boolean(user?.totp_enabled)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const result = await api.stepUp(password, requiresCode ? code : undefined)
      pending.resolve(result.step_up_token)
      onDone()
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  function onCancel() {
    pending.reject(new StepUpCancelled())
    onDone()
  }

  return (
    <Modal title={t('Подтверждение действия')} onClose={onCancel}>
      <p className="muted small">{t('Для этого действия подтвердите пароль.')}</p>
      <ErrorBox error={error} />
      <form className="form-stack" onSubmit={onSubmit}>
        <label>
          {t('Текущий пароль')}
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoFocus
            required
          />
        </label>
        {requiresCode ? (
          <label>
            {t('Код из приложения-аутентификатора или recovery code')}
            <input value={code} onChange={(e) => setCode(e.target.value)} required />
          </label>
        ) : null}
        <div className="form-actions">
          <button className="btn" type="button" onClick={onCancel}>
            {t('Отмена')}
          </button>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {busy ? t('Проверка...') : t('Подтвердить')}
          </button>
        </div>
      </form>
    </Modal>
  )
}

export function StepUpProvider({ children }: { children: ReactNode }) {
  const [pending, setPending] = useState<PendingStepUp | null>(null)

  const requestStepUp = useCallback(
    () =>
      new Promise<string>((resolve, reject) => {
        setPending({ resolve, reject })
      }),
    [],
  )

  return (
    <StepUpContext.Provider value={{ requestStepUp }}>
      {children}
      {pending ? <StepUpDialog pending={pending} onDone={() => setPending(null)} /> : null}
    </StepUpContext.Provider>
  )
}

export function useStepUp(): StepUpContextValue {
  const value = useContext(StepUpContext)
  if (!value) throw new Error('useStepUp must be used inside StepUpProvider')
  return value
}
