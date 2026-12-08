/**
 * Jobs page state lives in the URL (shareable links, working back button).
 * Every change except paging resets to page 1.
 */
import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router'
import type { FitBand } from '../../api/client'

export type SortKey = 'fit' | 'title' | 'company'
export const SORT_LABEL: Record<SortKey, string> = { fit: 'Best fit', title: 'Title', company: 'Company' }

export const MIN_FIT_OPTIONS: { value: '' | FitBand; label: string }[] = [
  { value: '', label: 'Any' },
  { value: 'weak', label: 'Weak+' },
  { value: 'partial', label: 'Partial+' },
  { value: 'good', label: 'Good+' },
  { value: 'strong', label: 'Strong' },
]

const BANDS: FitBand[] = ['weak', 'partial', 'good', 'strong']
const SORTS: SortKey[] = ['fit', 'title', 'company']

export interface JobParams {
  q: string
  location: string
  company: string
  role: string
  minFit: FitBand | ''
  hideAbove: boolean
  sort: SortKey
  page: number
}

export type TextFilterKey = 'q' | 'location' | 'company' | 'role'

/** URL key for each field (short, readable links). */
const URL_KEY: Record<keyof JobParams, string> = {
  q: 'q',
  location: 'location',
  company: 'company',
  role: 'role',
  minFit: 'fit',
  hideAbove: 'exp',
  sort: 'sort',
  page: 'page',
}

export function parseJobParams(sp: URLSearchParams): JobParams {
  const fit = sp.get(URL_KEY.minFit) as FitBand | null
  const sort = sp.get(URL_KEY.sort) as SortKey | null
  const page = Number.parseInt(sp.get(URL_KEY.page) ?? '1', 10)
  return {
    q: sp.get('q') ?? '',
    location: sp.get('location') ?? '',
    company: sp.get('company') ?? '',
    role: sp.get('role') ?? '',
    minFit: fit && BANDS.includes(fit) ? fit : '',
    hideAbove: sp.get(URL_KEY.hideAbove) === 'fits',
    sort: sort && SORTS.includes(sort) ? sort : 'fit',
    page: Number.isFinite(page) && page > 0 ? page : 1,
  }
}

export function useJobParams() {
  const [sp, setSp] = useSearchParams()
  const params = useMemo(() => parseJobParams(sp), [sp])

  const set = useCallback(
    (patch: Partial<JobParams>) => {
      setSp((prev) => {
        const next = new URLSearchParams(prev)
        for (const [k, v] of Object.entries(patch) as [keyof JobParams, JobParams[keyof JobParams]][]) {
          const key = URL_KEY[k]
          const str = k === 'hideAbove' ? (v ? 'fits' : '') : k === 'sort' && v === 'fit' ? '' : k === 'page' && v === 1 ? '' : String(v ?? '').trim()
          if (str) next.set(key, str)
          else next.delete(key)
        }
        if (!('page' in patch)) next.delete('page')
        return next
      })
    },
    [setSp],
  )

  const clearFilters = useCallback(() => {
    setSp((prev) => {
      const next = new URLSearchParams()
      const sort = prev.get('sort')
      if (sort) next.set('sort', sort)
      return next
    })
  }, [setSp])

  return { params, set, clearFilters, search: sp.toString() }
}

/** The active filters shown as removable chips. */
export function activeFilters(p: JobParams, mode: 'rank' | 'browse'): { key: keyof JobParams; label: string }[] {
  const out: { key: keyof JobParams; label: string }[] = []
  if (p.q) out.push({ key: 'q', label: `Search: ${p.q}` })
  if (p.location) out.push({ key: 'location', label: `Location: ${p.location}` })
  if (p.company) out.push({ key: 'company', label: `Company: ${p.company}` })
  if (p.role) out.push({ key: 'role', label: `Role: ${p.role}` })
  if (mode === 'rank' && p.minFit) out.push({ key: 'minFit', label: `Fit: ${MIN_FIT_OPTIONS.find((o) => o.value === p.minFit)?.label}` })
  if (mode === 'rank' && p.hideAbove) out.push({ key: 'hideAbove', label: 'Within my experience' })
  return out
}

/** Where "Back to results" goes: the last Jobs URL the user saw in this tab. */
const LAST_SEARCH_KEY = 'nokri.jobs.lastSearch'
export function rememberJobsSearch(search: string) {
  try {
    sessionStorage.setItem(LAST_SEARCH_KEY, search)
  } catch {
    // ignore
  }
}
export function lastJobsUrl(): string {
  let s = ''
  try {
    s = sessionStorage.getItem(LAST_SEARCH_KEY) ?? ''
  } catch {
    // ignore
  }
  return s ? `/jobs?${s}` : '/jobs'
}
