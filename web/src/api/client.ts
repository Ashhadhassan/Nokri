/**
 * Typed API client. Types come from src/api/schema.d.ts, generated from openapi.json
 * (`npm run gen:api`), so a contract change shows up as a type error here.
 */
import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

export type Schemas = components['schemas']
export type ParsedResume = Schemas['ParsedResume']
export type MatchResult = Schemas['MatchResult']
export type RankResponse = Schemas['RankResponse']
export type RankedJob = Schemas['RankedJobItem']
export type RankFilters = Schemas['RankFilters']
export type FitInfo = Schemas['FitInfo']
export type FitBand = FitInfo['fit_band']
export type ScoreComponents = Schemas['ScoreComponents']
export type JobSummary = Schemas['JobSummary']
export type JobDetail = Schemas['JobDetail']
export type JobSearchResponse = Schemas['JobSearchResponse']
export type GapResponse = Schemas['GapResponse']
export type SkillGap = Schemas['SkillGap']
export type ReviewResponse = Schemas['ReviewResponse']
export type AdminStats = Schemas['AdminStats']
export type Health = Schemas['HealthResponse']
export type EngineName = 'tfidf' | 'faiss' | 'lgbm'

/** Base path of the API. Vite (dev) and nginx (Docker) proxy /api to the FastAPI service. */
export const API_BASE = import.meta.env.VITE_API_BASE ?? '/api'

/** Optional API key: build-time VITE_API_KEY, or one saved in Settings (localStorage). */
export function apiKey(): string | undefined {
  return localStorage.getItem('nokri.apiKey') || import.meta.env.VITE_API_KEY || undefined
}

// Absolute URL so the same client works in the browser and under Vitest/jsdom.
export const api = createClient<paths>({
  baseUrl: new URL(API_BASE, window.location.origin).href.replace(/\/$/, ''),
  // Look fetch up per call (not once at import) so test interceptors that patch it are honoured.
  fetch: (req) => globalThis.fetch(req),
})

api.use({
  onRequest({ request }) {
    const key = apiKey()
    if (key) request.headers.set('X-API-Key', key)
    return request
  },
})

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** Unwrap an openapi-fetch result: return data or throw an ApiError with the API's `detail`. */
export function unwrap<T>(res: { data?: T; error?: unknown; response: Response }): T {
  if (res.error !== undefined || res.data === undefined) {
    const err = res.error as { detail?: unknown } | undefined
    const detail = typeof err?.detail === 'string' ? err.detail : res.response.statusText || 'Request failed'
    throw new ApiError(res.response.status, detail)
  }
  return res.data
}

/** Friendly text for an error from any API call. */
export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 401) return 'This server needs an API key. Add it in Settings.'
    if (e.status === 429) return 'Too many requests. Wait a moment and try again.'
    if (e.status === 501) return 'This feature is not available on this server yet.'
    if (e.status === 502 || e.status === 503 || e.status === 504)
      return 'The server is starting up or unreachable. Try again in a moment.'
    if (e.status >= 500) return 'The server had a problem. Try again shortly.'
    return e.message
  }
  if (e instanceof TypeError) return 'Cannot reach the server. Is the API running?'
  return e instanceof Error ? e.message : String(e)
}
