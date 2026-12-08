import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { SHORTLIST_EVENT, SHORTLIST_KEY } from '../../components/layout/shortlistCount'
import rank from '../../mocks/fixtures/rank.json'
import ComparePage from '../../pages/Compare'
import ShortlistPage from '../../pages/Shortlist'
import { renderWithApp, seedProfile } from '../../test/render'
import { csvCell, shortlistToCsv, snapshotOf, type SavedJob } from './store'

const [a, b, c] = rank.jobs as Parameters<typeof snapshotOf>[0][]
const seedShortlist = (items: SavedJob[]) => localStorage.setItem(SHORTLIST_KEY, JSON.stringify(items))

afterEach(() => vi.restoreAllMocks())

describe('CSV export', () => {
  it('escapes commas, quotes and newlines and blocks formula injection', () => {
    expect(csvCell('plain')).toBe('plain')
    expect(csvCell('London, UK')).toBe('"London, UK"')
    expect(csvCell('say "hi"')).toBe('"say ""hi"""')
    expect(csvCell('line1\nline2')).toBe('"line1\nline2"')
    expect(csvCell('=HYPERLINK("x")')).toBe(`"'=HYPERLINK(""x"")"`)
    expect(csvCell(null)).toBe('')
    expect(csvCell(67.8)).toBe('67.8')
  })

  it('builds one row per saved job with a header', () => {
    const job: SavedJob = { ...snapshotOf(a), company: 'Acme, Inc.', note: 'Ask "Sam", soon', saved_at: '2026-12-01T00:00:00.000Z' }
    const lines = shortlistToCsv([job]).trimEnd().split('\r\n')
    expect(lines[0]).toBe('Title,Company,Location,Role,Experience,Fit,Score,Matched skills,Missing skills,Note,Saved at')
    expect(lines[1]).toBe(
      'Software Engineer,"Acme, Inc.","San Jose, Costa Rica",DevOps Engineer,3 to 10 Years,strong,67.8,' +
        'Amazon Web Services; CI/CD; Docker; Kubernetes; Python; Web Services,' +
        'Ansible; Bash; DevOps; Google; Google Cloud Platform; Microsoft Azure; Solve Ict System Problems,' +
        '"Ask ""Sam"", soon",2026-12-01T00:00:00.000Z',
    )
  })

  it('Export CSV downloads the shortlist from the page', async () => {
    seedShortlist([{ ...snapshotOf(a), note: 'x, "y"' }, snapshotOf(b)])
    let blob: Blob | undefined
    const create = vi.fn((x: Blob) => {
      blob = x
      return 'blob:test'
    })
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const user = userEvent.setup()
    renderWithApp(<ShortlistPage />, { route: '/shortlist' })
    await user.click(screen.getByRole('button', { name: 'Export CSV' }))
    expect(click).toHaveBeenCalled()
    const text = await blob!.text()
    expect(text.split('\r\n')).toHaveLength(4) // BOM+header, 2 rows, trailing empty
    expect(text).toContain('"x, ""y"""')
  })
})

describe('Shortlist page', () => {
  it('lists saved jobs, edits notes and removes jobs (with the shortlist event)', async () => {
    seedShortlist([snapshotOf(a), snapshotOf(b)])
    const onEvent = vi.fn()
    window.addEventListener(SHORTLIST_EVENT, onEvent)
    const user = userEvent.setup()
    renderWithApp(<ShortlistPage />, { route: '/shortlist' })
    expect(screen.getByRole('heading', { level: 1, name: 'Shortlist' })).toBeInTheDocument()
    const items = screen.getAllByRole('article')
    expect(items).toHaveLength(2)
    await user.type(within(items[0]).getByLabelText(/Note/), 'Call Sam')
    expect(JSON.parse(localStorage.getItem(SHORTLIST_KEY)!)[0].note).toBe('Call Sam')
    await user.click(within(items[1]).getByRole('button', { name: `Remove ${b.title} at ${b.company}` }))
    expect(screen.getAllByRole('article')).toHaveLength(1)
    expect(JSON.parse(localStorage.getItem(SHORTLIST_KEY)!)).toHaveLength(1)
    expect(onEvent).toHaveBeenCalled()
    window.removeEventListener(SHORTLIST_EVENT, onEvent)
  })

  it('shows an empty state', () => {
    renderWithApp(<ShortlistPage />, { route: '/shortlist' })
    expect(screen.getByText('No saved jobs yet')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Find jobs' })).toHaveAttribute('href', '/jobs')
  })

  it('Export PDF prints', async () => {
    seedShortlist([snapshotOf(a)])
    const print = vi.spyOn(window, 'print').mockImplementation(() => {})
    const user = userEvent.setup()
    renderWithApp(<ShortlistPage />, { route: '/shortlist' })
    await user.click(screen.getByRole('button', { name: 'Export PDF' }))
    expect(print).toHaveBeenCalled()
  })

  it('Compare selected needs 2 picks and caps at 3', async () => {
    seedShortlist([snapshotOf(a), snapshotOf(b), snapshotOf(c), snapshotOf(rank.jobs[3] as typeof a)])
    const user = userEvent.setup()
    renderWithApp(<ShortlistPage />, { route: '/shortlist' })
    const compare = screen.getByRole('button', { name: /Compare selected/ })
    expect(compare).toBeDisabled()
    const boxes = screen.getAllByRole('checkbox')
    await user.click(boxes[0])
    await user.click(boxes[1])
    expect(screen.getByRole('button', { name: 'Compare selected (2)' })).toBeEnabled()
    await user.click(boxes[2])
    expect(boxes[3]).toBeDisabled()
  })
})

describe('Compare page', () => {
  it('shows 2 jobs side by side and can remove a column', async () => {
    seedProfile(['Python'], 7)
    seedShortlist([snapshotOf(a), snapshotOf(b)])
    const user = userEvent.setup()
    renderWithApp(<ComparePage />, { route: `/compare?ids=${a.job_id},${b.job_id}` })
    const table = screen.getByRole('table')
    const cols = within(table).getAllByRole('columnheader')
    expect(cols).toHaveLength(2)
    expect(cols[0]).toHaveTextContent('Software Engineer')
    const rowNames = within(table).getAllByRole('rowheader').map((r) => r.textContent)
    expect(rowNames).toEqual(['Fit', 'Score', 'Company', 'Location', 'Role', 'Experience', 'Skills you have', 'Skills missing', 'Only in this job'])
    const fitRow = within(table).getByRole('rowheader', { name: 'Fit' }).closest('tr')!
    expect(within(fitRow).getAllByText('Strong fit')).toHaveLength(2)
    const expRow = within(table).getByRole('rowheader', { name: 'Experience' }).closest('tr')!
    expect(expRow).toHaveTextContent('3 to 10 Years')
    expect(expRow).toHaveTextContent('Meets 3–10 yrs')
    // Skills only in the first job (not in the second job's matched/missing/detail skills).
    const uniqRow = within(table).getByRole('rowheader', { name: 'Only in this job' }).closest('tr')!
    await waitFor(() => expect(within(uniqRow).getAllByRole('cell')[0]).toHaveTextContent('CI/CD'))

    await user.click(screen.getByRole('button', { name: `Remove ${b.title} at ${b.company} from comparison` }))
    expect(await screen.findByText('Pick at least two jobs to compare')).toBeInTheDocument()
  })

  it('shows an empty state with fewer than 2 ids', () => {
    renderWithApp(<ComparePage />, { route: '/compare' })
    expect(screen.getByText('Pick at least two jobs to compare')).toBeInTheDocument()
  })
})
