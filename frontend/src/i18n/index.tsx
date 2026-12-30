import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import common from './dicts/common'
import wizard from './dicts/wizard'
import network from './dicts/network'
import peers from './dicts/peers'
import system from './dicts/system'

export type Language = 'ru' | 'en'
export type TFunction = (key: string, vars?: Record<string, string | number>) => string

const dictionaries: Record<Language, Record<string, string>> = {
  ru: {},
  en: {
    ...common,
    ...wizard,
    ...network,
    ...peers,
    ...system,
  },
}

const LANGUAGE_KEY = 'nebula_lang'
let activeLocale = 'ru-RU'

export function currentLocale(): string {
  return activeLocale
}

function interpolate(template: string, vars?: Record<string, string | number>): string {
  if (!vars) return template
  return template.replace(/\{(\w+)\}/g, (match, name: string) => {
    const value = vars[name]
    return value === undefined ? match : String(value)
  })
}

function detectLanguage(): Language {
  try {
    const saved = localStorage.getItem(LANGUAGE_KEY)
    if (saved === 'ru' || saved === 'en') return saved
  } catch {
    /* ignore */
  }
  const browser = typeof navigator !== 'undefined' ? navigator.language.toLowerCase() : 'ru'
  return browser.startsWith('en') ? 'en' : 'ru'
}

function localeFor(lang: Language): string {
  return lang === 'en' ? 'en-US' : 'ru-RU'
}

interface I18nContextValue {
  lang: Language
  locale: string
  setLang: (lang: Language) => void
  t: TFunction
}

const I18nContext = createContext<I18nContextValue | null>(null)

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Language>(detectLanguage)
  const locale = localeFor(lang)
  activeLocale = locale

  useEffect(() => {
    document.documentElement.lang = lang
    try {
      localStorage.setItem(LANGUAGE_KEY, lang)
    } catch {
      /* ignore */
    }
  }, [lang])

  const value = useMemo<I18nContextValue>(() => {
    const dictionary = dictionaries[lang]
    const t: TFunction = (key, vars) => interpolate(dictionary[key] ?? key, vars)
    return {
      lang,
      locale,
      setLang: setLangState,
      t,
    }
  }, [lang, locale])

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>
}

export function useI18n(): I18nContextValue {
  const value = useContext(I18nContext)
  if (!value) throw new Error('useI18n must be used inside I18nProvider')
  return value
}

export function LanguageSwitch() {
  const { lang, setLang } = useI18n()
  return (
    <div className="lang-switch" role="group" aria-label="Language">
      <button
        type="button"
        className={lang === 'ru' ? 'active' : ''}
        onClick={() => setLang('ru')}
      >
        RU
      </button>
      <button
        type="button"
        className={lang === 'en' ? 'active' : ''}
        onClick={() => setLang('en')}
      >
        EN
      </button>
    </div>
  )
}
