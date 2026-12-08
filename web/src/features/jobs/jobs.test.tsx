import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { createMemoryRouter, RouterProvider, useLocation } from 'react-router'
import { ToastProvider } from '../../components/ui'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SHORTLIST_EVENT, SHORTLIST_KEY } from '../../components/layout/shortlistCount'
import { server } from '../../mocks/server'
import JobDetailPage from '../../pages/JobDetail'
import JobsPage from '../../pages/Jobs'
import { ProfileProvider } from '../../state/profile'
import { renderWithApp, seedProfile } from '../../test/render'

function LocationProbe() {
  const loc = useLocation()
  return <output data-testid="location">{loc.pathname + loc.search}</output>
}

const JobsWithProbe = () => (
  <>
    <JobsPage />
    <LocationProbe />
  </>
)

/** Record every API request (path + JSON body) the page makes. */
function recordRequests() {
  const seen: { method: string; path: string; search: string; body: unknown }[] = []
  const listener = async ({ request }: { request: Request }) => {
    const url = new URL(request.url)
    let body: unknown = null
    if (request.method === 'POST') body = await request.clone().json().catch(() => null)
    seen.push({ method: request.method, path: url.pathname, search: url.search, body })
  }
  server.events.on('request:start', listener)
  return seen
}

beforeEach(() => {
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
})
afterEach(() => {
  server.events.removeAllListeners()
  vi.restoreAllMocks()
})

const rankBodies = (seen: ReturnType<typeof recordRequests>) =>
  seen.filter((r) => r.path === '/api/rank').map((r) => r.body as { filters?: Record<string, string>; top_k: number })

describe('Jobs page with a profile', () => {
  it('renders ranked job cards with fit bands', async () => {
    seedProfile()
    const seen = recordRequests()
    renderWithApp(<JobsPage />, { route: '/jobs' })
    expect(screen.getByRole('heading', { level: 1, name: 'Jobs for you' })).toBeInTheDocument()
    const cards = await screen.findAllByRole('article')
    expect(cards).toHaveLength(10) // 20 results, 10 per page
    const first = within(cards[0])
    expect(first.getByRole('heading', { level: 3, name: 'Software Engineer' })).toBeInTheDocument()
    expect(first.getByText('Strong fit')).toHaveAttribute('title', 'Raw score 67.8/100')
    expect(first.getByRole('link', { name: 'View details' })).toHaveAttribute('href', '/jobs/161230026511942')
    expect(first.getByText('+241 similar postings', { exact: false })).toBeInTheDocument()
    expect(screen.getByText('20 matches · page 1 of 2')).toBeInTheDocument()
    const body = rankBodies(seen)[0]
    expect(body.top_k).toBe(50)
    expect(body).toMatchObject({ resume_text: expect.any(String), experience_years: 6 })
  })

  it('a text filter updates the URL and the /rank request (debounced)', async () => {
    seedProfile()
    const seen = recordRequests()
    const user = userEvent.setup()
    renderWithApp(<JobsWithProbe />, { route: '/jobs' })
    await screen.findAllByRole('article')
    await user.type(screen.getByLabelText('Location'), 'London')
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/jobs?location=London'))
    await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(2))
    // One request for the initial load and one for the committed value, not one per keystroke.
    const bodies = rankBodies(seen)
    expect(bodies.at(-1)?.filters).toEqual({ location: 'London' })
    expect(bodies.length).toBe(2)
    expect(screen.getByRole('button', { name: 'Remove filter Location: London' })).toBeInTheDocument()
  })

  it('minimum fit filter sends min_fit_band and can be cleared', async () => {
    seedProfile()
    const seen = recordRequests()
    const user = userEvent.setup()
    renderWithApp(<JobsWithProbe />, { route: '/jobs' })
    await screen.findAllByRole('article')
    await user.selectOptions(screen.getByLabelText('Minimum fit'), 'strong')
    await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(2))
    expect(screen.getByTestId('location')).toHaveTextContent('fit=strong')
    expect(rankBodies(seen).at(-1)?.filters).toEqual({ min_fit_band: 'strong' })
    for (const card of screen.getAllByRole('article')) expect(within(card).getByText('Strong fit')).toBeInTheDocument()

    await user.click(screen.getAllByRole('button', { name: 'Clear filters' })[0])
    await waitFor(() => expect(screen.getAllByRole('article')).toHaveLength(10))
    expect(screen.getByTestId('location')).toHaveTextContent(/^\/jobs$/)
  })

  it('reads filters from the URL and shows an empty state with Clear filters', async () => {
    seedProfile()
    const user = userEvent.setup()
    renderWithApp(<JobsWithProbe />, { route: '/jobs?location=Atlantis' })
    expect(await screen.findByText('No jobs match these filters')).toBeInTheDocument()
    expect(screen.getByLabelText('Location')).toHaveValue('Atlantis')
    await user.click(within(screen.getByText('No jobs match these filters').parentElement!).getByRole('button', { name: 'Clear filters' }))
    expect(await screen.findAllByRole('article')).toHaveLength(10)
    expect(screen.getByLabelText('Location')).toHaveValue('')
  })

  it('sorts by title on the client', async () => {
    seedProfile()
    const user = userEvent.setup()
    renderWithApp(<JobsWithProbe />, { route: '/jobs' })
    await screen.findAllByRole('article')
    await user.selectOptions(screen.getByLabelText('Sort'), 'title')
    expect(screen.getByTestId('location')).toHaveTextContent('sort=title')
    const titles = screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent ?? '')
    expect(titles).toEqual([...titles].sort((a, b) => a.localeCompare(b)))
  })

  it('paginates 10 per page', async () => {
    seedProfile()
    const user = userEvent.setup()
    renderWithApp(<JobsWithProbe />, { route: '/jobs' })
    await screen.findAllByRole('article')
    await user.click(screen.getByRole('button', { name: /Next/ }))
    expect(screen.getByTestId('location')).toHaveTextContent('page=2')
    expect(screen.getAllByRole('article')).toHaveLength(10)
    expect(screen.getByRole('button', { name: /Next/ })).toBeDisabled()
  })

  it('Save toggles aria-pressed, writes the shortlist and fires the shortlist event', async () => {
    seedProfile()
    const user = userEvent.setup()
    const onEvent = vi.fn()
    window.addEventListener(SHORTLIST_EVENT, onEvent)
    renderWithApp(<JobsPage />, { route: '/jobs' })
    const card = within((await screen.findAllByRole('article'))[0])
    const save = card.getByRole('button', { name: 'Save' })
    expect(save).toHaveAttribute('aria-pressed', 'false')
    await user.click(save)
    expect(card.getByRole('button', { name: 'Saved' })).toHaveAttribute('aria-pressed', 'true')
    const stored = JSON.parse(localStorage.getItem(SHORTLIST_KEY) ?? '[]')
    expect(stored).toHaveLength(1)
    expect(stored[0]).toMatchObject({ job_id: '161230026511942', title: 'Software Engineer', fit_band: 'strong', score: 67.8 })
    expect(onEvent).toHaveBeenCalledTimes(1)
    await user.click(card.getByRole('button', { name: 'Saved' }))
    expect(card.getByRole('button', { name: 'Save' })).toHaveAttribute('aria-pressed', 'false')
    expect(JSON.parse(localStorage.getItem(SHORTLIST_KEY) ?? '[]')).toHaveLength(0)
    expect(onEvent).toHaveBeenCalledTimes(2)
    window.removeEventListener(SHORTLIST_EVENT, onEvent)
  })

  it('feedback posts once, persists the vote and undoes locally', async () => {
    seedProfile()
    const seen = recordRequests()
    const user = userEvent.setup()
    renderWithApp(<JobsPage />, { route: '/jobs' })
    const card = within((await screen.findAllByRole('article'))[0])
    await user.click(card.getByRole('button', { name: 'Good match' }))
    expect(card.getByRole('button', { name: 'Good match' })).toHaveAttribute('aria-pressed', 'true')
    expect(JSON.parse(localStorage.getItem('nokri.feedback.v1') ?? '{}')).toEqual({ '161230026511942': 'up' })
    await waitFor(() => expect(seen.filter((r) => r.path === '/api/feedback')).toHaveLength(1))
    expect(seen.find((r) => r.path === '/api/feedback')?.body).toMatchObject({ job_id: '161230026511942', thumbs_up: true, engine: 'lgbm' })
    await user.click(card.getByRole('button', { name: 'Good match' }))
    expect(card.getByRole('button', { name: 'Good match' })).toHaveAttribute('aria-pressed', 'false')
    expect(JSON.parse(localStorage.getItem('nokri.feedback.v1') ?? '{}')).toEqual({})
    expect(seen.filter((r) => r.path === '/api/feedback')).toHaveLength(1)
  })

  it('Compare checkboxes show a compare link once two are picked (max 3)', async () => {
    seedProfile()
    const user = userEvent.setup()
    renderWithApp(<JobsPage />, { route: '/jobs' })
    const boxes = (await screen.findAllByRole('article')).map((a) => within(a).getByRole('checkbox', { name: 'Compare' }))
    await user.click(boxes[0])
    expect(screen.queryByRole('link', { name: /Compare \(/ })).not.toBeInTheDocument()
    await user.click(boxes[1])
    expect(screen.getByRole('link', { name: 'Compare (2)' })).toHaveAttribute('href', '/compare?ids=161230026511942%2C2808730603865187')
    await user.click(boxes[2])
    expect(boxes[3]).toBeDisabled()
  })

  it('shows an error with retry when /rank fails', async () => {
    seedProfile()
    server.use(http.post('/api/rank', () => HttpResponse.json({ detail: 'boom' }, { status: 500 })))
    renderWithApp(<JobsPage />, { route: '/jobs' })
    expect(await screen.findByRole('alert')).toHaveTextContent('The server had a problem')
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })
})

describe('Jobs page without a profile', () => {
  it('browses with GET /jobs and never calls /rank', async () => {
    const seen = recordRequests()
    const user = userEvent.setup()
    renderWithApp(<JobsWithProbe />, { route: '/jobs' })
    expect(screen.getByRole('heading', { level: 1, name: 'Browse jobs' })).toBeInTheDocument()
    expect(screen.getByText('Add your resume to see how well you fit each job')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Add your resume' })).toHaveAttribute('href', '/')
    const cards = await screen.findAllByRole('article')
    expect(cards).toHaveLength(10)
    expect(within(cards[0]).queryByText(/fit$/)).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Minimum fit')).not.toBeInTheDocument()
    const list = seen.filter((r) => r.path === '/api/jobs')
    expect(list.some((r) => r.search.includes('page_size=10'))).toBe(true)

    await user.type(screen.getByRole('searchbox', { name: 'Search jobs' }), 'designer')
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('q=designer'))
    await waitFor(() => expect(seen.some((r) => r.path === '/api/jobs' && r.search.includes('q=designer'))).toBe(true))
    expect(seen.some((r) => r.path === '/api/rank')).toBe(false)
  })
})

describe('Job detail', () => {
  const route = { route: '/jobs/161230026511942', path: '/jobs/:jobId' }

  it('highlights skill spans as matched / neutral with a profile', async () => {
    seedProfile(['Python', 'CI/CD'], 7)
    renderWithApp(<JobDetailPage />, route)
    expect(await screen.findByRole('heading', { level: 1, name: 'Software Engineer' })).toBeInTheDocument()
    await screen.findByText('Why this score')
    const ci = document.querySelector('mark[data-skill="CI/CD"]')
    const devops = document.querySelector('mark[data-skill="DevOps"]')
    expect(ci).toHaveAttribute('data-kind', 'matched')
    expect(ci).toHaveTextContent('CI/CD (skill you have)')
    expect(devops).toHaveTextContent('DevOps')
    expect(screen.getByRole('button', { name: 'Save' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('uses neutral highlights and no fit panel without a profile', async () => {
    renderWithApp(<JobDetailPage />, route)
    await screen.findByRole('heading', { level: 1, name: 'Software Engineer' })
    const marks = document.querySelectorAll('mark[data-skill]')
    expect(marks.length).toBe(2)
    marks.forEach((m) => expect(m).toHaveAttribute('data-kind', 'neutral'))
    expect(screen.getByRole('link', { name: 'Add your resume' })).toBeInTheDocument()
  })

  it('reuses a cached /rank result instead of calling /match', async () => {
    seedProfile()
    const seen = recordRequests()
    const user = userEvent.setup()
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const router = createMemoryRouter(
      [
        { path: '/jobs', element: <JobsPage /> },
        { path: '/jobs/:jobId', element: <JobDetailPage /> },
      ],
      { initialEntries: ['/jobs'] },
    )
    render(
      <QueryClientProvider client={qc}>
        <ProfileProvider>
          <ToastProvider>
            <RouterProvider router={router} />
          </ToastProvider>
        </ProfileProvider>
      </QueryClientProvider>,
    )
    await screen.findAllByRole('article')
    // Navigate within the same QueryClient: the detail page should find the job in the rank cache.
    await user.click(within(screen.getAllByRole('article')[0]).getByRole('link', { name: 'View details' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Software Engineer' })).toBeInTheDocument()
    expect(await screen.findByText('Why this score')).toBeInTheDocument()
    expect(screen.getByText('Better than 98% of matches')).toBeInTheDocument() // percentile from the /rank item
    expect(seen.some((r) => r.path === '/api/match')).toBe(false)
    expect(screen.getByRole('link', { name: 'Back to results' })).toHaveAttribute('href', '/jobs')
  })

  it('shows a friendly not-found page on 404', async () => {
    renderWithApp(<JobDetailPage />, { route: '/jobs/does-not-exist', path: '/jobs/:jobId' })
    expect(await screen.findByText("We couldn't find that job")).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to results' })).toHaveAttribute('href', '/jobs')
  })
})
