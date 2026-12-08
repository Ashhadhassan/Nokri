import { screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import type { AdminStats } from '../../api/client'
import adminStats from '../../mocks/fixtures/admin_stats.json'
import { server } from '../../mocks/server'
import { renderWithApp } from '../../test/render'
import AdminPage from '../../pages/Admin'
import { benchmarkTables, cacheHitRate, formatMetric, humanizeUptime, metricLabel, niceAxis } from './logic'

describe('admin logic', () => {
  it('cache hit rate is hits / (hits + misses)', () => {
    expect(cacheHitRate(412, 960)).toBeCloseTo(412 / 1372)
    expect(cacheHitRate(1, 3)).toBe(0.25)
    expect(cacheHitRate(0, 0)).toBeNull()
  })

  it('humanises uptime', () => {
    expect(humanizeUptime(86400)).toBe('1d 0h')
    expect(humanizeUptime(4500)).toBe('1h 15m')
    expect(humanizeUptime(59)).toBe('59s')
    expect(humanizeUptime(undefined)).toBe('–')
  })

  it('formats [mean, lo, hi] and [lo, hi] lists and skips scalars', () => {
    expect(formatMetric([0.721377, 0.692621, 0.750273])).toBe('0.721 [0.693–0.750]')
    expect(formatMetric([-0.0747, 0.0237])).toBe('[−0.075, 0.024]')
    expect(formatMetric([-0.075, -0.1318, -0.0177])).toBe('−0.075 [−0.132 – −0.018]')
    expect(formatMetric(12.6)).toBeNull()
  })

  it('labels comparison metrics', () => {
    expect(metricLabel('ndcg@5')).toBe('NDCG@5')
    expect(metricLabel('mrr')).toBe('MRR')
    expect(metricLabel('ndcg@5_minus_tfidf')).toBe('NDCG@5 vs tfidf')
    expect(metricLabel('ndcg@5_minus_tfidf_job_ci')).toBe('NDCG@5 vs tfidf (job-clustered CI)')
  })

  it('builds one table per benchmark, skipping non-list values, with the best engine per metric', () => {
    const [hf, legacy] = benchmarkTables(adminStats as AdminStats)
    expect(hf.label).toBe('Human-labelled pairs (held-out jobs)')
    expect(legacy.label).toBe('Legacy 100-pair set (heuristic labels)')
    expect(hf.metrics.map((m) => m.key)).not.toContain('score_ms_p95')
    expect(hf.best['ndcg@5']).toBe('tfidf')
    expect(legacy.best['ndcg@5']).toBe('lgbm')
    // CI-only metrics don't get a winner.
    expect(hf.best['ndcg@5_minus_tfidf_job_ci']).toBeUndefined()
    expect(hf.cells.tfidf['ndcg@5_minus_tfidf']).toBeNull()
  })

  it('picks a readable axis', () => {
    expect(niceAxis(27)).toEqual({ top: 30, step: 10 })
    expect(niceAxis(0)).toEqual({ top: 1, step: 1 })
  })
})

describe('Admin page', () => {
  it('shows KPIs including the cache hit rate', async () => {
    renderWithApp(<AdminPage />)
    expect(screen.getByRole('heading', { level: 1, name: 'Admin' })).toBeInTheDocument()
    const cache = await screen.findByTestId('kpi-cache')
    expect(cache).toHaveTextContent('30.0%') // 412 / (412 + 960)
    expect(cache).toHaveTextContent('412 hits / 1,372 lookups')
    expect(screen.getByTestId('kpi-feedback')).toHaveTextContent('128')
    expect(screen.getByTestId('kpi-thumbs')).toHaveTextContent('64%')
    expect(screen.getByTestId('kpi-requests')).toHaveTextContent('5,310')
    expect(screen.getByTestId('kpi-uptime')).toHaveTextContent('1d 0h')
    expect(screen.getByTestId('kpi-jobs')).toHaveTextContent('337')
    expect(within(screen.getByTestId('kpi-engines')).getByText('lgbm')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /feedback per day, last 7 days/i })).toHaveAccessibleName(/Total 128/)
  })

  it('renders benchmark tables with formatted intervals and the best engine marked', async () => {
    renderWithApp(<AdminPage />)
    const table = await screen.findByRole('table', { name: /human-labelled pairs/i })
    expect(within(table).getByRole('columnheader', { name: 'NDCG@5 vs tfidf' })).toBeInTheDocument()
    expect(within(table).getByRole('columnheader', { name: 'NDCG@5 vs tfidf (job-clustered CI)' })).toBeInTheDocument()
    const best = within(table).getByText('0.721 [0.693–0.750]').closest('td')!
    expect(best).toHaveTextContent('Best:')
    expect(within(table).getByText('[−0.075, 0.024]')).toBeInTheDocument()
    expect(within(table).queryByText(/score_ms/)).not.toBeInTheDocument()
    const latency = screen.getByRole('table', { name: /rank latency/i })
    expect(within(latency).getByText('4.5 ms').closest('td')).toHaveTextContent('Best:')
  })

  it.each([401, 403])('asks for an admin API key on %i', async (status) => {
    server.use(http.get('/api/admin/stats', () => HttpResponse.json({ detail: 'Forbidden' }, { status })))
    renderWithApp(<AdminPage />)
    expect(await screen.findByText('An admin API key is needed')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open Settings' })).toHaveAttribute('href', '/settings')
  })

  it('shows other errors with a retry', async () => {
    server.use(http.get('/api/admin/stats', () => HttpResponse.json({ detail: 'boom' }, { status: 500 })))
    renderWithApp(<AdminPage />)
    expect(await screen.findByText('The server had a problem. Try again shortly.', {}, { timeout: 5000 })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })
})
