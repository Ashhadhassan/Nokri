/**
 * Shortlist of saved jobs. Kept only in this browser (localStorage), in line with the
 * no-storage privacy stance. The header badge reads the array length from SHORTLIST_KEY
 * and listens for SHORTLIST_EVENT, which every write dispatches.
 */
import { useCallback, useMemo } from 'react'
import type { FitBand, JobDetail, JobSummary, RankedJob } from '../../api/client'
import { SHORTLIST_EVENT, SHORTLIST_KEY } from '../../components/layout/shortlistCount'
import { bandFromScore } from '../../lib/fit'
import { createPersisted, usePersisted } from './persisted'

export interface SavedJob {
  job_id: string
  title: string
  company: string | null
  location: string | null
  role: string | null
  experience?: string | null
  score: number | null
  fit_band: FitBand | null
  matched_skills: string[]
  missing_skills: string[]
  saved_at: string
  note?: string
}

const isSavedJob = (v: unknown): v is SavedJob =>
  typeof v === 'object' && v !== null && typeof (v as SavedJob).job_id === 'string' && typeof (v as SavedJob).title === 'string'

export const shortlistStore = createPersisted<SavedJob[]>({
  storage: () => localStorage,
  key: SHORTLIST_KEY,
  fallback: [],
  valid: (v) => Array.isArray(v) && v.every(isSavedJob),
  event: SHORTLIST_EVENT,
})

type SnapshotSource = RankedJob | JobSummary | JobDetail

/** Build a shortlist snapshot from whatever job shape the page has. */
export function snapshotOf(
  job: SnapshotSource,
  fit?: { score: number; fit_band?: FitBand | null; matched_skills?: string[]; missing_skills?: string[] } | null,
): SavedJob {
  const ranked = 'score' in job ? (job as RankedJob) : null
  const score = fit?.score ?? ranked?.score ?? null
  const band = fit?.fit_band ?? ranked?.fit?.fit_band ?? (score != null ? bandFromScore(score) : null)
  return {
    job_id: job.job_id,
    title: job.title,
    company: job.company ?? null,
    location: job.location ?? null,
    role: job.role ?? null,
    experience: job.experience ?? null,
    score,
    fit_band: band,
    matched_skills: fit?.matched_skills ?? ranked?.matched_skills ?? [],
    missing_skills: fit?.missing_skills ?? ranked?.missing_skills ?? [],
    saved_at: new Date().toISOString(),
  }
}

export function useShortlist() {
  const items = usePersisted(shortlistStore)
  const ids = useMemo(() => new Set(items.map((j) => j.job_id)), [items])

  const has = useCallback((id: string) => ids.has(id), [ids])
  const add = useCallback((job: SavedJob) => {
    shortlistStore.update((list) => (list.some((j) => j.job_id === job.job_id) ? list : [job, ...list]))
  }, [])
  const remove = useCallback((id: string) => {
    shortlistStore.update((list) => list.filter((j) => j.job_id !== id))
  }, [])
  /** Save if not saved, else remove. Returns true when the job is now saved. */
  const toggle = useCallback((job: SavedJob) => {
    const saved = shortlistStore.get().some((j) => j.job_id === job.job_id)
    if (saved) shortlistStore.update((list) => list.filter((j) => j.job_id !== job.job_id))
    else shortlistStore.update((list) => [job, ...list])
    return !saved
  }, [])
  const setNote = useCallback((id: string, note: string) => {
    shortlistStore.update((list) => list.map((j) => (j.job_id === id ? { ...j, note } : j)))
  }, [])
  const get = useCallback((id: string) => items.find((j) => j.job_id === id), [items])

  return { items, has, add, remove, toggle, setNote, get }
}

// ---------------------------------------------------------------------------------------
// CSV export

const CSV_HEADER = ['Title', 'Company', 'Location', 'Role', 'Experience', 'Fit', 'Score', 'Matched skills', 'Missing skills', 'Note', 'Saved at']

/** Quote a CSV cell (RFC 4180) and neutralise spreadsheet formula injection. */
export function csvCell(value: string | number | null | undefined): string {
  if (value == null) return ''
  let s = String(value)
  if (typeof value === 'string' && /^[=+\-@\t\r]/.test(s)) s = `'${s}`
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

export function shortlistToCsv(items: SavedJob[]): string {
  const rows = items.map((j) => [
    j.title,
    j.company,
    j.location,
    j.role,
    j.experience,
    j.fit_band,
    j.score != null ? j.score.toFixed(1) : null,
    j.matched_skills.join('; '),
    j.missing_skills.join('; '),
    j.note,
    j.saved_at,
  ])
  return [CSV_HEADER, ...rows].map((r) => r.map(csvCell).join(',')).join('\r\n') + '\r\n'
}

/** Trigger a client-side download. The BOM makes Excel read UTF-8 correctly. */
export function downloadCsv(filename: string, csv: string) {
  const blob = new Blob(['﻿', csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 0)
}
