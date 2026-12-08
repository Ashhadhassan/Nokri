import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import match from '../../mocks/fixtures/match.json'
import { server } from '../../mocks/server'
import MatchPage from '../../pages/Match'
import { renderWithApp, seedProfile } from '../../test/render'
import { ordinal, requiredRange } from './format'

const JD = 'We are hiring a backend engineer with Python, Go, Kafka and GraphQL experience. 3 to 8 years.'

async function checkFit(title = 'Backend Engineer') {
  await userEvent.type(screen.getByLabelText(/Job title/), title)
  await userEvent.type(screen.getByLabelText('Job description'), JD)
  await userEvent.click(screen.getByRole('button', { name: 'Check fit' }))
}

describe('Match', () => {
  it('requires a job description', async () => {
    seedProfile()
    renderWithApp(<MatchPage />)
    await userEvent.click(screen.getByRole('button', { name: 'Check fit' }))
    expect(screen.getByText('Paste a job description to check.')).toBeInTheDocument()
    expect(screen.getByLabelText('Job description')).toHaveAttribute('aria-invalid', 'true')
  })

  it('shows the fit band, breakdown, experience and skills', async () => {
    const bodies: Record<string, unknown>[] = []
    server.use(
      http.post('*/api/match', async ({ request }) => {
        bodies.push((await request.json()) as Record<string, unknown>)
        return HttpResponse.json(match)
      }),
    )
    localStorage.setItem('nokri.engine', 'faiss')
    seedProfile(['Python', 'Docker', 'SQL'], 6)
    renderWithApp(<MatchPage />)
    await checkFit()

    const badge = await screen.findByText('Good fit')
    expect(badge).toHaveAttribute('title', 'Raw score 63.2/100')
    expect(screen.getByText('88th percentile')).toBeInTheDocument()
    expect(screen.getByText(match.explanation)).toBeInTheDocument()
    expect(screen.getByText('Requires 3–8 yrs')).toBeInTheDocument()
    expect(screen.getByText(/you have 7/)).toBeInTheDocument()
    expect(screen.getByText('Meets the requirement')).toBeInTheDocument()
    expect(screen.getByText('Skills covered')).toBeInTheDocument()
    expect(screen.getByText('80%')).toBeInTheDocument()
    expect(screen.getByText('Overall similarity')).toBeInTheDocument()
    for (const s of match.missing_skills) expect(screen.getByRole('button', { name: `Add ${s}` })).toBeInTheDocument()

    expect(bodies[0]).toMatchObject({
      resume_text: 'Backend engineer with Python, Docker and SQL.',
      experience_years: 6,
      job_title: 'Backend Engineer',
      job_description: JD,
      model: 'faiss',
    })
    expect(bodies[0]).not.toHaveProperty('skills_override')
  })

  it('"Add" puts a missing skill in the profile and re-runs the match', async () => {
    const bodies: { skills_override?: string[] }[] = []
    server.events.on('request:start', async ({ request }) => {
      if (request.url.endsWith('/api/match')) bodies.push((await request.clone().json()) as { skills_override?: string[] })
    })
    seedProfile(['Python', 'Docker', 'SQL'], 6)
    renderWithApp(<MatchPage />)
    await checkFit()
    await screen.findByText('Good fit')

    await userEvent.click(screen.getByRole('button', { name: 'Add Go' }))

    const stored = JSON.parse(sessionStorage.getItem('nokri.profile.v1')!) as { skills: string[] }
    expect(stored.skills).toEqual(['Python', 'Docker', 'SQL', 'Go'])
    // The previous result stays on screen while the new one loads.
    expect(screen.getByText('Good fit')).toBeInTheDocument()
    // The mock moves overridden skills to "matched", so Go stops being a missing skill.
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Add Go' })).not.toBeInTheDocument())
    expect(screen.getByRole('button', { name: 'Add GraphQL' })).toBeInTheDocument()
    expect(screen.getByText(/4 skills, 6 years of experience/)).toBeInTheDocument()
    await waitFor(() => expect(bodies).toHaveLength(2))
    expect(bodies[1].skills_override).toEqual(['Python', 'Docker', 'SQL', 'Go'])
    server.events.removeAllListeners()
  })

  it('falls back to a band from the raw score when the API has no fit info', async () => {
    server.use(http.post('*/api/match', () => HttpResponse.json({ ...match, score: 72.4, fit: null })))
    seedProfile()
    renderWithApp(<MatchPage />)
    await checkFit()
    expect(await screen.findByText('Strong fit')).toHaveAttribute('title', 'Raw score 72.4/100')
    expect(screen.getByText(/does not provide a score breakdown/)).toBeInTheDocument()
  })

  it('shows API errors with a retry', async () => {
    server.use(http.post('*/api/match', () => HttpResponse.json({ detail: 'nope' }, { status: 503 }), { once: true }))
    seedProfile()
    renderWithApp(<MatchPage />)
    await checkFit()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('The server is starting up or unreachable. Try again in a moment.')
    await userEvent.click(within(alert).getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Good fit')).toBeInTheDocument()
  })
})

describe('match formatting', () => {
  it('formats experience ranges and percentiles', () => {
    expect(requiredRange(5, 15)).toBe('5–15 yrs')
    expect(requiredRange(3, null)).toBe('3+ yrs')
    expect(requiredRange(null, 2)).toBe('up to 2 yrs')
    expect(requiredRange(null, null)).toBeNull()
    expect(ordinal(88)).toBe('88th')
    expect(ordinal(91)).toBe('91st')
    expect(ordinal(12)).toBe('12th')
    expect(ordinal(23)).toBe('23rd')
  })
})
