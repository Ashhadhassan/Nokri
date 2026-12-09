/**
 * MSW handlers for every endpoint in openapi.json, backed by fixtures generated from
 * real API responses (v2-only fields synthesised). Light logic (filters, paging,
 * skills_override) so UI tracks can exercise their features with no backend.
 */
import { delay, http, HttpResponse } from 'msw'
import type { FitBand, GapResponse, JobDetail, JobSearchResponse, MatchResult, RankResponse, RankedJob } from '../api/client'
import adminStats from './fixtures/admin_stats.json'
import gaps from './fixtures/gaps.json'
import health from './fixtures/health.json'
import jobDetail from './fixtures/job_detail.json'
import jobs from './fixtures/jobs.json'
import match from './fixtures/match.json'
import parse from './fixtures/parse.json'
import rank from './fixtures/rank.json'
import review from './fixtures/review.json'

const A = '/api'
const BANDS: FitBand[] = ['weak', 'partial', 'good', 'strong']
const lc = (s?: string | null) => (s ?? '').toLowerCase()

/** Move overridden skills from missing to matched (and back) so what-if edits visibly change results. */
function applyOverride<T extends { matched_skills?: string[]; missing_skills?: string[] }>(item: T, override?: string[]): T {
  if (!override) return item
  const have = new Set(override.map(lc))
  const all = [...(item.matched_skills ?? []), ...(item.missing_skills ?? [])]
  return { ...item, matched_skills: all.filter((s) => have.has(lc(s))), missing_skills: all.filter((s) => !have.has(lc(s))) }
}

function rescoreBand(job: RankedJob): RankedJob {
  if (!job.fit) return job
  const matched = job.matched_skills ?? []
  const total = matched.length + (job.missing_skills ?? []).length || 1
  const cov = matched.length / total
  const band: FitBand = cov >= 0.75 ? 'strong' : cov >= 0.5 ? 'good' : cov >= 0.25 ? 'partial' : 'weak'
  return { ...job, fit: { ...job.fit, fit_band: band, components: { ...job.fit.components, skill_coverage: Math.round(cov * 1000) / 1000 } } }
}

export const handlers = [
  http.get(`${A}/health/ready`, () => HttpResponse.json(health)),
  http.get(`${A}/engines`, () => HttpResponse.json({ default: health.default_engine, available: health.engines, unavailable: {} })),

  http.post(`${A}/parse`, async () => {
    await delay(400)
    return HttpResponse.json(parse)
  }),

  http.post(`${A}/match`, async ({ request }) => {
    const body = (await request.json()) as { skills_override?: string[]; job_title?: string }
    await delay(300)
    return HttpResponse.json({ ...applyOverride(match as MatchResult, body.skills_override), title: body.job_title ?? match.title })
  }),

  http.post(`${A}/rank`, async ({ request }) => {
    const body = (await request.json()) as {
      top_k?: number
      skills_override?: string[]
      filters?: { location?: string; company?: string; title?: string; role?: string; min_fit_band?: FitBand }
    }
    const f = body.filters ?? {}
    let items = (rank as RankResponse).jobs.map((j) => (body.skills_override ? rescoreBand(applyOverride(j, body.skills_override)) : j))
    if (f.location) items = items.filter((j) => lc(j.location).includes(lc(f.location)))
    if (f.company) items = items.filter((j) => lc(j.company).includes(lc(f.company)))
    if (f.title) items = items.filter((j) => lc(j.title).includes(lc(f.title)))
    if (f.role) items = items.filter((j) => lc(j.role).includes(lc(f.role)))
    if (f.min_fit_band) {
      const min = BANDS.indexOf(f.min_fit_band)
      items = items.filter((j) => j.fit && BANDS.indexOf(j.fit.fit_band) >= min)
    }
    items = items.slice(0, body.top_k ?? 10).map((j, i) => ({ ...j, rank: i + 1 }))
    await delay(500)
    return HttpResponse.json({ ...rank, returned_count: items.length, jobs: items }, { headers: { 'X-Cache': 'miss' } })
  }),

  http.post(`${A}/feedback`, () => HttpResponse.json({ status: 'recorded', id: Math.floor(Math.random() * 1000) })),

  http.get(`${A}/jobs`, async ({ request }) => {
    const p = new URL(request.url).searchParams
    const page = Number(p.get('page') ?? 1)
    const size = Number(p.get('page_size') ?? 20)
    const q = lc(p.get('q'))
    let items = (jobs as JobSearchResponse).items
    if (q) items = items.filter((j) => [j.title, j.role, j.company, ...(j.skills ?? [])].some((s) => lc(s).includes(q)))
    for (const k of ['location', 'company', 'role'] as const) {
      const v = lc(p.get(k))
      if (v) items = items.filter((j) => lc(j[k]).includes(v))
    }
    await delay(250)
    return HttpResponse.json({ ...jobs, total: items.length, page, page_size: size, items: items.slice((page - 1) * size, page * size) })
  }),

  http.get(`${A}/jobs/:jobId`, async ({ params }) => {
    const id = String(params.jobId)
    const fromRank = (rank as RankResponse).jobs.find((j) => j.job_id === id)
    const fromList = (jobs as JobSearchResponse).items.find((j) => j.job_id === id)
    if (!fromRank && !fromList && id !== jobDetail.job_id) return HttpResponse.json({ detail: 'Job not found' }, { status: 404 })
    await delay(200)
    const base = jobDetail as JobDetail
    return HttpResponse.json({
      ...base,
      ...(fromList ?? {}),
      ...(fromRank ? { job_id: id, title: fromRank.title, company: fromRank.company, location: fromRank.location, role: fromRank.role, experience: fromRank.experience } : {}),
    })
  }),

  http.post(`${A}/insights/gaps`, async () => {
    await delay(600)
    return HttpResponse.json(gaps as GapResponse)
  }),
  http.post(`${A}/resume/review`, async () => {
    await delay(300)
    return HttpResponse.json(review)
  }),
  http.get(`${A}/admin/stats`, () => HttpResponse.json(adminStats)),
]
