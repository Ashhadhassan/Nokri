/** Small persisted UI settings (theme, engine, API key) in localStorage. */
import { useCallback, useSyncExternalStore } from 'react'
import type { EngineName } from '../api/client'

type Theme = 'light' | 'dark'
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())
const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => listeners.delete(l)
}

function useStored<T extends string>(key: string, fallback: T): [T, (v: T | null) => void] {
  const value = useSyncExternalStore(subscribe, () => (localStorage.getItem(key) as T | null) ?? fallback)
  const set = useCallback(
    (v: T | null) => {
      if (v === null) localStorage.removeItem(key)
      else localStorage.setItem(key, v)
      emit()
    },
    [key],
  )
  return [value, set]
}

export function useTheme(): [Theme, () => void] {
  const systemDark = typeof matchMedia !== 'undefined' && matchMedia('(prefers-color-scheme: dark)').matches
  const [theme, setTheme] = useStored<Theme>('nokri.theme', systemDark ? 'dark' : 'light')
  const toggle = useCallback(() => {
    const next = theme === 'dark' ? 'light' : 'dark'
    document.documentElement.classList.toggle('dark', next === 'dark')
    setTheme(next)
  }, [theme, setTheme])
  return [theme, toggle]
}

/** '' means "use the server's default engine". Only shown under Settings → Advanced. */
export const useEngine = () => useStored<EngineName | ''>('nokri.engine', '')
export const useApiKeySetting = () => useStored<string>('nokri.apiKey', '')
