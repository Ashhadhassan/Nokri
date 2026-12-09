/**
 * Header badge count. Reads the shortlist that Track C stores under this key
 * (an array of saved jobs) and updates on the 'nokri:shortlist' window event.
 */
import { useSyncExternalStore } from 'react'

export const SHORTLIST_KEY = 'nokri.shortlist.v1'
export const SHORTLIST_EVENT = 'nokri:shortlist'

function read(): number {
  try {
    return (JSON.parse(localStorage.getItem(SHORTLIST_KEY) ?? '[]') as unknown[]).length
  } catch {
    return 0
  }
}

export function useShortlistCount(): number {
  return useSyncExternalStore((cb) => {
    window.addEventListener(SHORTLIST_EVENT, cb)
    window.addEventListener('storage', cb)
    return () => {
      window.removeEventListener(SHORTLIST_EVENT, cb)
      window.removeEventListener('storage', cb)
    }
  }, read)
}
