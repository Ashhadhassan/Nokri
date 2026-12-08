/**
 * Data hooks for the job explorer. Query keys include the profile fields that change
 * results (resume text, skills_override, experience_years) and the engine, so a
 * what-if edit on the profile refetches automatically.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useMemo } from 'react'
import { api, ApiError, unwrap, type EngineName, type FitBand, type JobDetail, type RankResponse, type RankedJob } from '../../api/client'
import { useProfile } from '../../state/profile'
import { useEngine } from '../../state/settings'
import { createPersisted, usePersisted } from '../shortlist/persisted'
import type { SavedJob } from '../shortlist/store'

export const RANK_TOP_K = 50
export const BROWSE_PAGE_SIZE = 10

export interface RankFilterInput {
  location?: string
  company?: string
  role?: string
  min_fit_band?: FitBand | ''
}

interface ProfileKey {
  resume_text: string
  skills_override?: string[]
  experience_years?: number
  model?: EngineName
}

/** Profile + engine part of every personalised request (and of its query key). */
export function useProfileRequest(): ProfileKey | null {
  const { profile, requestBody } = useProfile()
  const [engine] = useEngine()
  return useMemo(() => {
    if (!profile) return null
    const body: ProfileKey = requestBody()
    if (engine) body.model = engine
    return body
    // requestBody is recreated with `profile`; depending on profile keeps this stable.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profile, engine])
}

const clean = (f: RankFilterInput) => {
  const out: Record<string, string> = {}
  for (const [k, v] of Object.entries(f)) if (typeof v === 'string' && v.trim()) out[k] = v.trim()
  return out as { location?: string; company?: string; role?: string; min_fit_band?: FitBand }
}

export function useRankedJobs(filters: RankFilterInput) {
  const profileReq = useProfileRequest()
  const f = clean(filters)
  return useQuery({
    queryKey: ['rank', profileReq, RANK_TOP_K, f],
    queryFn: async ({ signal }) =>
      unwrap(await api.POST('/rank', { body: { ...profileReq!, top_k: RANK_TOP_K, filters: f }, signal })),
    enabled: !!profileReq,
    placeholderData: keepPreviousData,
  })
}

export interface JobSearchInput {
  q?: string
  location?: string
  company?: string
  role?: string
  page: number
  pageSize?: number
}

export function useJobSearch(input: JobSearchInput, enabled = true) {
  const query = {
    ...clean({ location: input.location, company: input.company, role: input.role }),
    ...(input.q?.trim() ? { q: input.q.trim() } : {}),
    page: input.page,
    page_size: input.pageSize ?? BROWSE_PAGE_SIZE,
  }
  return useQuery({
    queryKey: ['jobs', query],
    queryFn: async ({ signal }) => unwrap(await api.GET('/jobs', { params: { query }, signal })),
    enabled,
    placeholderData: keepPreviousData,
  })
}

/** Facet values (location, company, role) across the whole corpus, for filter suggestions. */
export function useJobFacets() {
  return useQuery({
    queryKey: ['jobs', 'facets'],
    queryFn: async ({ signal }) => unwrap(await api.GET('/jobs', { params: { query: { page: 1, page_size: 1 } }, signal })).facets ?? {},
    staleTime: Infinity,
  })
}

export function useJobDetail(jobId: string | undefined) {
  return useQuery({
    queryKey: ['job', jobId],
    queryFn: async ({ signal }) => unwrap(await api.GET('/jobs/{job_id}', { params: { path: { job_id: jobId! } }, signal })),
    enabled: !!jobId,
    staleTime: 5 * 60_000,
    retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 1,
  })
}

/** Look for this job in any cached /rank result made with the current profile. */
export function findRankedInCache(qc: QueryClient, jobId: string, profileReq: ProfileKey | null): { job: RankedJob; engine: string } | null {
  if (!profileReq) return null
  const want = JSON.stringify(profileReq)
  for (const [key, data] of qc.getQueriesData<RankResponse>({ queryKey: ['rank'] })) {
    if (!data || JSON.stringify(key[1]) !== want) continue
    const job = data.jobs.find((j) => j.job_id === jobId)
    if (job) return { job, engine: data.engine }
  }
  return null
}

/**
 * The user's fit for one job: a cached /rank item when available (no extra request),
 * otherwise POST /match with the job's description.
 */
export function useJobFit(detail: JobDetail | undefined) {
  const qc = useQueryClient()
  const profileReq = useProfileRequest()
  const cached = useMemo(
    () => (detail ? findRankedInCache(qc, detail.job_id, profileReq) : null),
    [qc, detail, profileReq],
  )
  const match = useQuery({
    queryKey: ['match', profileReq, detail?.job_id],
    queryFn: async ({ signal }) =>
      unwrap(
        await api.POST('/match', {
          body: { ...profileReq!, job_description: detail!.description, job_title: detail!.title },
          signal,
        }),
      ),
    enabled: !!profileReq && !!detail && !cached,
    staleTime: 5 * 60_000,
  })
  if (cached) return { data: cached.job, source: 'rank' as const, isLoading: false, error: null, refetch: match.refetch }
  return { data: match.data, source: 'match' as const, isLoading: match.isLoading, error: match.error, refetch: match.refetch }
}

// ---------------------------------------------------------------------------------------
// Feedback: one vote per job, remembered in this browser so the buttons show lasting state.

export type Vote = 'up' | 'down'
export const feedbackStore = createPersisted<Record<string, Vote>>({
  storage: () => localStorage,
  key: 'nokri.feedback.v1',
  fallback: {},
  valid: (v) => typeof v === 'object' && v !== null && !Array.isArray(v),
})

const ENGINES: EngineName[] = ['tfidf', 'faiss', 'lgbm']

export function useFeedback(jobId: string, engine?: string) {
  const votes = usePersisted(feedbackStore)
  const vote = votes[jobId] ?? null
  const mutation = useMutation({
    mutationFn: async (up: boolean) =>
      unwrap(
        await api.POST('/feedback', {
          body: {
            job_id: jobId,
            thumbs_up: up,
            engine: ENGINES.includes(engine as EngineName) ? (engine as EngineName) : null,
            resume_id: 'anonymous',
          },
        }),
      ),
  })

  /** Clicking the chosen vote again undoes it locally (no request). */
  const choose = (v: Vote) => {
    const prev = vote
    if (prev === v) {
      feedbackStore.update(({ [jobId]: _drop, ...rest }) => rest)
      return
    }
    feedbackStore.update((all) => ({ ...all, [jobId]: v }))
    mutation.mutate(v === 'up', {
      onError: () =>
        feedbackStore.update(({ [jobId]: _drop, ...rest }) => (prev ? { ...rest, [jobId]: prev } : rest)),
    })
  }

  return { vote, choose, pending: mutation.isPending, error: mutation.error }
}

// ---------------------------------------------------------------------------------------
// Compare selection on the Jobs page (this tab only). Holds snapshots so the Compare page
// can show fit data for jobs that are not on the shortlist.

export const COMPARE_MAX = 3
export const compareStore = createPersisted<SavedJob[]>({
  storage: () => sessionStorage,
  key: 'nokri.compare.v1',
  fallback: [],
  valid: Array.isArray,
})

export function useCompareSelection() {
  const items = usePersisted(compareStore)
  return {
    items,
    has: (id: string) => items.some((j) => j.job_id === id),
    toggle: (job: SavedJob) =>
      compareStore.update((list) =>
        list.some((j) => j.job_id === job.job_id)
          ? list.filter((j) => j.job_id !== job.job_id)
          : list.length >= COMPARE_MAX
            ? list
            : [...list, job],
      ),
    clear: () => compareStore.set([]),
    full: items.length >= COMPARE_MAX,
  }
}
