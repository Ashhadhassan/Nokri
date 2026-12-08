/**
 * A tiny JSON value persisted in Web Storage and readable through useSyncExternalStore.
 * The parsed value is cached per raw string, so React sees a stable snapshot until the
 * stored text actually changes (including changes from other tabs via the 'storage' event).
 */
import { useSyncExternalStore } from 'react'

export interface Persisted<T> {
  get: () => T
  set: (next: T) => void
  update: (fn: (prev: T) => T) => void
  subscribe: (cb: () => void) => () => void
}

/** Subscribe a component to a persisted value. */
export function usePersisted<T>(p: Persisted<T>): T {
  return useSyncExternalStore(p.subscribe, p.get, p.get)
}

export function createPersisted<T>(opts: {
  storage: () => Storage
  key: string
  fallback: T
  /** Reject malformed stored data (returns false → fallback). */
  valid?: (v: unknown) => boolean
  /** Window event dispatched after every write (other parts of the app listen for it). */
  event?: string
}): Persisted<T> {
  const { storage, key, fallback, valid, event } = opts
  const listeners = new Set<() => void>()
  let cacheRaw: string | null | undefined
  let cacheVal: T = fallback

  const read = (): string | null => {
    try {
      return storage().getItem(key)
    } catch {
      return null
    }
  }

  const get = (): T => {
    const raw = read()
    if (raw !== cacheRaw) {
      cacheRaw = raw
      try {
        const parsed: unknown = raw ? JSON.parse(raw) : fallback
        cacheVal = !valid || valid(parsed) ? (parsed as T) : fallback
      } catch {
        cacheVal = fallback
      }
    }
    return cacheVal
  }

  const notify = () => listeners.forEach((l) => l())

  const set = (next: T) => {
    try {
      storage().setItem(key, JSON.stringify(next))
    } catch {
      // Storage full or blocked (private mode): keep working for this render pass.
    }
    notify()
    if (event) window.dispatchEvent(new Event(event))
  }

  const subscribe = (cb: () => void) => {
    listeners.add(cb)
    const onStorage = (e: StorageEvent) => {
      if (e.key === key || e.key === null) cb()
    }
    window.addEventListener('storage', onStorage)
    if (event) window.addEventListener(event, cb)
    return () => {
      listeners.delete(cb)
      window.removeEventListener('storage', onStorage)
      if (event) window.removeEventListener(event, cb)
    }
  }

  return {
    get,
    set,
    update: (fn) => set(fn(get())),
    subscribe,
  }
}
