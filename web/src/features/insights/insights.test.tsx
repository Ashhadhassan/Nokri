import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import type { FitBand, GapResponse, RankResponse, RankedJob } from '../../api/client'
import { server } from '../../mocks/server'
import { renderWithApp, seedProfile } from '../../test/render'
import InsightsPage from '../../pages/Insights'
import { bandCounts, bandDeltas, buildHeadline, headlineText, signed, visibleGaps } from './logic'

const gap = (skill: string, unlocks: number, job_count: number, ids: string[] = []) => ({
  skill,
  unlocks,
  job_count,
  share: job_count / 20,
  example_job_ids: ids,
})

const GAPS: GapResponse = {
  analyzed_jobs: 20,
  current_skills: ['Python', 'Docker', 'SQL'],
  // Deliberately unsorted, and one the user already has.
  gaps: [gap('React', 4, 4), gap('Kubernetes', 9, 10, ['j1']), gap('Docker', 7, 7), gap('AWS', 6, 12), gap('CI/CD', 6, 8)],
}

const job = (id: string, rank: number, band: FitBand): RankedJob => ({
  rank,
  job_id: id,
  title: `Job ${id}`,
  company: 'Acme',
  location: 'Remote',
  score: 50,
  matched_skills: [],
  missing_skills: [],
  explanation: '',
  posting_count: 1,
  fit: { fit_band: band, percentile: 50, components: { skill_coverage: 0.5, text_similarity: 0.5, experience_fit: null, title_similarity: 0.5 } },
})

function rankWith(jobs: RankedJob[]): RankResponse {
  return { engine: 'tfidf', total_indexed: 337, returned_count: jobs.length, jobs }
}

function useGapsHandler(bodies: unknown[] = []) {
  server.use(
    http.post('/api/insights/gaps', async ({ request }) => {
      bodies.push(await request.json())
      return HttpResponse.json(GAPS)
    }),
  )
}

describe('insights logic', () => {
  it('sorts gaps by unlocks then job count and hides known skills (case-insensitive)', () => {
    const out = visibleGaps(GAPS.gaps, ['docker'])
    expect(out.map((g) => g.skill)).toEqual(['Kubernetes', 'AWS', 'CI/CD', 'React'])
  })

  it('headline never claims more jobs than were analysed', () => {
    const h = buildHeadline([gap('A', 9, 9), gap('B', 8, 8), gap('C', 7, 7)], 20)!
    expect(h.upTo).toBe(20)
    expect(headlineText(h)).toBe('Learning A, B and C would improve your fit for up to 20 of your top 20 jobs')
    expect(buildHeadline([gap('A', 0, 3)], 20)).toBeNull()
  })

  it('counts bands and signs deltas', () => {
    const before = bandCounts([job('1', 1, 'good'), job('2', 2, 'weak')])
    const after = bandCounts([job('1', 1, 'strong'), job('2', 2, 'good')])
    expect(bandDeltas(before, after)).toEqual({ strong: 1, good: 0, partial: 0, weak: -1 })
    expect(signed(3)).toBe('+3')
    expect(signed(0)).toBe('±0')
  })
})

describe('Insights page', () => {
  it('renders gaps sorted with an honest headline', async () => {
    seedProfile()
    useGapsHandler()
    renderWithApp(<InsightsPage />)
    expect(screen.getByRole('heading', { level: 1, name: 'Insights' })).toBeInTheDocument()
    const headline = await screen.findByTestId('gap-headline')
    // Docker is already in the profile, so it is skipped: 9 + 6 + 6 = 21, capped at 20 analysed jobs.
    expect(headline).toHaveTextContent('Learning Kubernetes, AWS and CI/CD would improve your fit for up to 20 of your top 20 jobs')
    const list = screen.getByRole('list', { name: /skill gaps/i })
    const names = within(list)
      .getAllByRole('heading', { level: 3 })
      .map((h) => h.textContent)
    expect(names).toEqual(['Kubernetes', 'AWS', 'CI/CD', 'React'])
    expect(within(list).getByText('60% of jobs (12)')).toBeInTheDocument()
    expect(within(list).getByRole('link', { name: /example job 1|Job j1/i })).toHaveAttribute('href', '/jobs/j1')
  })

  it('"I know this" adds the skill to the profile and removes the gap', async () => {
    seedProfile()
    const bodies: { skills_override?: string[] }[] = []
    useGapsHandler(bodies as unknown[])
    renderWithApp(<InsightsPage />)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'I know Kubernetes' }))
    expect(await screen.findByText('Added Kubernetes to your profile')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'I know Kubernetes' })).not.toBeInTheDocument()
    const stored = JSON.parse(sessionStorage.getItem('nokri.profile.v1')!)
    expect(stored.skills).toContain('Kubernetes')
    // The roadmap refetches with the new skill as an override.
    await waitFor(() => expect(bodies.some((b) => b.skills_override?.includes('Kubernetes'))).toBe(true))
  })

  it('what-if ticks re-rank with the ticked skill and show band deltas', async () => {
    seedProfile()
    useGapsHandler()
    const rankBodies: { skills_override?: string[]; top_k?: number }[] = []
    server.use(
      http.post('/api/rank', async ({ request }) => {
        const body = (await request.json()) as { skills_override?: string[]; top_k?: number }
        rankBodies.push(body)
        const learned = body.skills_override?.includes('AWS')
        return HttpResponse.json(
          rankWith(
            learned
              ? [job('a', 1, 'strong'), job('b', 2, 'good'), job('c', 3, 'good')]
              : [job('a', 1, 'good'), job('b', 2, 'partial'), job('c', 3, 'weak')],
          ),
        )
      }),
    )
    renderWithApp(<InsightsPage />)
    const user = userEvent.setup()
    const awsRow = (await screen.findByRole('heading', { level: 3, name: 'AWS' })).closest('li')!
    await user.click(within(awsRow).getByRole('checkbox'))

    await waitFor(() => expect(rankBodies.some((b) => b.skills_override?.includes('AWS'))).toBe(true), { timeout: 3000 })
    const after = rankBodies.find((b) => b.skills_override?.includes('AWS'))!
    expect(after.skills_override).toEqual(expect.arrayContaining(['Python', 'Docker', 'SQL', 'AWS']))
    expect(after.top_k).toBe(25)

    expect(await screen.findByText('+1 Strong', {}, { timeout: 3000 })).toBeInTheDocument()
    expect(within(screen.getByTestId('band-weak')).getByText('−1 Weak')).toBeInTheDocument()
    expect(screen.getByText('improves from Partial to Good')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /add these skills to my profile/i }))
    expect(JSON.parse(sessionStorage.getItem('nokri.profile.v1')!).skills).toContain('AWS')
  })

  it('shows a congratulatory empty state when there are no gaps', async () => {
    seedProfile()
    server.use(http.post('/api/insights/gaps', () => HttpResponse.json({ ...GAPS, gaps: [] })))
    renderWithApp(<InsightsPage />)
    expect(await screen.findByText('No skill gaps in your top matches')).toBeInTheDocument()
  })

  it('explains a 501 from an older server and offers a retry', async () => {
    seedProfile()
    server.use(http.post('/api/insights/gaps', () => HttpResponse.json({ detail: 'Not implemented' }, { status: 501 })))
    renderWithApp(<InsightsPage />)
    expect(await screen.findByText('This feature is not available on this server yet.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })
})
