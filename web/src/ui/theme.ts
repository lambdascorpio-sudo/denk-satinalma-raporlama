import { useCallback, useEffect, useState } from 'react'

/** Tasarım adlandırması: <html data-tema="acik|koyu"> (mesaj3 ds-bilesenler). */
export type Theme = 'acik' | 'koyu'
export const THEME_KEY = 'denk-ui-tema'

/** Kayıtlı tema → yoksa işletim sistemi tercihi → yoksa açık. */
export function initialTheme(): Theme {
  try {
    const v = localStorage.getItem(THEME_KEY)
    if (v === 'acik' || v === 'koyu') return v
  } catch {
    /* depolama kapalı olabilir */
  }
  if (typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches) return 'koyu'
  return 'acik'
}

export function applyTheme(t: Theme): void {
  document.documentElement.dataset.tema = t
}

export function useTheme(): [Theme, (t: Theme) => void] {
  const [theme, setThemeState] = useState<Theme>(initialTheme)
  useEffect(() => {
    applyTheme(theme)
  }, [theme])
  const setTheme = useCallback((t: Theme) => {
    setThemeState(t)
    try {
      localStorage.setItem(THEME_KEY, t)
    } catch {
      /* yoksay */
    }
  }, [])
  return [theme, setTheme]
}
