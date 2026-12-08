import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { FileText, Search, SearchX, SlidersHorizontal, X } from 'lucide-react'
import { PageHeader } from '../../components/layout/PageHeader'
import { Button, Drawer, EmptyState, ErrorBox } from '../../components/ui'
import { errorMessage } from '../../api/client'
import { plural, years } from '../../lib/format'
import { useProfile } from '../../state/profile'
import { CompareBar } from './CompareBar'
import { DebouncedInput, FilterPanel } from './FilterPanel'
import { BROWSE_PAGE_SIZE, useJobFacets, useJobSearch, useRankedJobs } from './hooks'
import { JobCard, JobCardSkeleton } from './JobCard'
import { linkButton } from './linkButton'
import { Pagination } from './Pagination'
import { RANK_PAGE_SIZE, sortJobs } from './sort'
import { activeFilters, SORT_LABEL, useJobParams, type JobParams, type SortKey } from './params'


type JobParamsApi = ReturnType<typeof useJobParams>

/** Shared frame: filter sidebar (a drawer on small screens), toolbar, chips, results. */
function ExplorerFrame({
  mode,
  jp,
  count,
  toolbar,
  children,
}: {
  mode: 'rank' | 'browse'
  jp: JobParamsApi
  count: ReactNode
  toolbar?: ReactNode
  children: ReactNode
}) {
  const facets = useJobFacets()
  const [drawerOpen, setDrawerOpen] = useState(false)
  const chips = activeFilters(jp.params, mode)
  const panel = (inDrawer: boolean) => (
    <FilterPanel
      inDrawer={inDrawer}
      mode={mode}
      params={jp.params}
      facets={facets.data}
      onChange={jp.set}
      onClear={jp.clearFilters}
      activeCount={chips.length}
    />
  )
  const removeChip = (key: keyof JobParams) => jp.set({ [key]: key === 'hideAbove' ? false : '' } as Partial<JobParams>)

  return (
    <div className="grid gap-6 lg:grid-cols-[260px_minmax(0,1fr)] lg:gap-8">
      <aside aria-label="Filters" className="hidden lg:block">
        <div className="sticky top-20 rounded-[var(--radius-card)] border border-line bg-surface p-5 shadow-[var(--shadow-card)]">{panel(false)}</div>
      </aside>
      <Drawer open={drawerOpen} onClose={() => setDrawerOpen(false)} title="Filters">
        {panel(true)}
        <Button className="mt-6 w-full" onClick={() => setDrawerOpen(false)}>
          Show results
        </Button>
      </Drawer>

      <section aria-label="Results" className="min-w-0 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm font-medium" aria-live="polite" aria-atomic="true">
            {count}
          </p>
          <div className="flex items-center gap-2">
            {toolbar}
            <Button variant="secondary" size="sm" className="lg:hidden" onClick={() => setDrawerOpen(true)} aria-haspopup="dialog">
              <SlidersHorizontal className="size-4" aria-hidden />
              Filters
              {chips.length > 0 && <span className="rounded-full bg-brand px-1.5 text-[11px] font-semibold leading-4 text-brand-ink">{chips.length}</span>}
            </Button>
          </div>
        </div>
        {chips.length > 0 && (
          <ul aria-label="Active filters" className="flex flex-wrap items-center gap-2">
            {chips.map((c) => (
              <li key={c.key}>
                <button
                  type="button"
                  onClick={() => removeChip(c.key)}
                  aria-label={`Remove filter ${c.label}`}
                  className="inline-flex items-center gap-1 rounded-full border border-line bg-surface py-1 pl-3 pr-2 text-xs font-medium hover:bg-surface-2"
                >
                  {c.label}
                  <X className="size-3.5 text-muted" aria-hidden />
                </button>
              </li>
            ))}
            <li>
              <button type="button" onClick={jp.clearFilters} className="px-1 text-xs font-semibold text-brand hover:underline">
                Clear filters
              </button>
            </li>
          </ul>
        )}
        {children}
        <CompareBar />
      </section>
    </div>
  )
}

function ResultsList<T extends { job_id: string }>({
  items,
  fetching,
  render,
}: {
  items: T[]
  fetching: boolean
  render: (item: T) => ReactNode
}) {
  return (
    <ul aria-busy={fetching || undefined} className={fetching ? 'space-y-3 opacity-60 transition-opacity' : 'space-y-3 transition-opacity'}>
      {items.map((j) => (
        <li key={j.job_id}>{render(j)}</li>
      ))}
    </ul>
  )
}

const Skeletons = () => (
  <div className="space-y-3" aria-busy="true" aria-label="Loading jobs">
    {[0, 1, 2, 3].map((i) => (
      <JobCardSkeleton key={i} />
    ))}
  </div>
)

function NoResults({ filtered, onClear }: { filtered: boolean; onClear: () => void }) {
  return (
    <EmptyState
      icon={<SearchX className="size-8" aria-hidden />}
      title={filtered ? 'No jobs match these filters' : 'No jobs found'}
      action={
        filtered ? (
          <Button variant="secondary" onClick={onClear}>
            Clear filters
          </Button>
        ) : undefined
      }
    >
      {filtered ? 'Try a broader location, company or role, or lower the minimum fit.' : 'There are no jobs to show yet.'}
    </EmptyState>
  )
}

function useScrollTopOnPage(page: number) {
  const first = useRef(true)
  useEffect(() => {
    if (first.current) {
      first.current = false
      return
    }
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [page])
}

export function RankedJobs() {
  const jp = useJobParams()
  const { params } = jp
  const { profile, edited } = useProfile()
  const sortId = useId()
  const query = useRankedJobs({ location: params.location, company: params.company, role: params.role, min_fit_band: params.minFit })
  useScrollTopOnPage(params.page)

  const all = useMemo(() => {
    const jobs = query.data?.jobs ?? []
    const visible = params.hideAbove ? jobs.filter((j) => j.fit?.experience?.status !== 'below') : jobs
    return sortJobs(visible, params.sort)
  }, [query.data, params.hideAbove, params.sort])

  const pageCount = Math.max(1, Math.ceil(all.length / RANK_PAGE_SIZE))
  const page = Math.min(params.page, pageCount)
  const shown = all.slice((page - 1) * RANK_PAGE_SIZE, page * RANK_PAGE_SIZE)
  const filtered = activeFilters(params, 'rank').length > 0
  const linkState = { from: `/jobs${jp.search ? `?${jp.search}` : ''}` }

  const skills = profile?.skills.length ?? 0
  const subtitle = (
    <>
      Ranked against your resume · {plural(skills, 'skill')}
      {profile?.experienceYears != null && <> · {years(profile.experienceYears)}</>}
      {edited && <> · edited</>} ·{' '}
      <Link to="/profile" className="font-medium text-brand hover:underline">
        Edit profile
      </Link>
    </>
  )

  return (
    <>
      <PageHeader title="Jobs for you" subtitle={subtitle} />
      <ExplorerFrame
        mode="rank"
        jp={jp}
        count={query.data ? (all.length === 0 ? 'No matches' : `${plural(all.length, 'match', 'matches')}${pageCount > 1 ? ` · page ${page} of ${pageCount}` : ''}`) : query.isLoading ? 'Finding your matches…' : ''}
        toolbar={
          <div className="flex items-center gap-2">
            <label htmlFor={sortId} className="text-sm text-muted">
              Sort
            </label>
            <select
              id={sortId}
              value={params.sort}
              onChange={(e) => jp.set({ sort: e.target.value as SortKey })}
              className="h-8 rounded-lg border border-line bg-surface px-2 text-sm text-ink focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/30"
            >
              {(Object.keys(SORT_LABEL) as SortKey[]).map((k) => (
                <option key={k} value={k}>
                  {SORT_LABEL[k]}
                </option>
              ))}
            </select>
          </div>
        }
      >
        {query.isError && !query.data ? (
          <ErrorBox onRetry={() => void query.refetch()}>{errorMessage(query.error)}</ErrorBox>
        ) : !query.data ? (
          <Skeletons />
        ) : all.length === 0 ? (
          <NoResults filtered={filtered} onClear={jp.clearFilters} />
        ) : (
          <>
            {query.isError && <ErrorBox onRetry={() => void query.refetch()}>{errorMessage(query.error)}</ErrorBox>}
            <ResultsList items={shown} fetching={query.isFetching} render={(j) => <JobCard job={j} engine={query.data?.engine} linkState={linkState} />} />
            <Pagination page={page} pageCount={pageCount} onPage={(p) => jp.set({ page: p })} />
          </>
        )}
      </ExplorerFrame>
    </>
  )
}

export function BrowseJobs() {
  const jp = useJobParams()
  const { params } = jp
  const query = useJobSearch({ q: params.q, location: params.location, company: params.company, role: params.role, page: params.page })
  useScrollTopOnPage(params.page)
  const total = query.data?.total ?? 0
  const pageCount = Math.max(1, Math.ceil(total / (query.data?.page_size || BROWSE_PAGE_SIZE)))
  const filtered = activeFilters(params, 'browse').length > 0
  const linkState = { from: `/jobs${jp.search ? `?${jp.search}` : ''}` }

  return (
    <>
      <PageHeader title="Browse jobs" subtitle="Search every job in the index." />
      <div className="mb-6 flex flex-col items-start gap-3 rounded-[var(--radius-card)] border border-brand/30 bg-brand-soft px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
        <p className="flex items-center gap-2 text-sm font-medium">
          <FileText className="size-5 shrink-0 text-brand" aria-hidden />
          Add your resume to see how well you fit each job
        </p>
        <Link to="/" className={linkButton('primary', 'h-9 shrink-0')}>
          Add your resume
        </Link>
      </div>
      <ExplorerFrame
        mode="browse"
        jp={jp}
        count={query.data ? (total === 0 ? 'No jobs' : `${plural(total, 'job')}${pageCount > 1 ? ` · page ${params.page} of ${pageCount}` : ''}`) : query.isLoading ? 'Loading jobs…' : ''}
      >
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
          <DebouncedInput
            type="search"
            aria-label="Search jobs"
            placeholder="Search by title, role, company or skill"
            value={params.q}
            onCommit={(v) => jp.set({ q: v })}
            className="h-11 pl-9"
          />
        </div>
        {query.isError && !query.data ? (
          <ErrorBox onRetry={() => void query.refetch()}>{errorMessage(query.error)}</ErrorBox>
        ) : !query.data ? (
          <Skeletons />
        ) : query.data.items.length === 0 ? (
          <NoResults filtered={filtered} onClear={jp.clearFilters} />
        ) : (
          <>
            <ResultsList items={query.data.items} fetching={query.isFetching} render={(j) => <JobCard job={j} linkState={linkState} />} />
            <Pagination page={params.page} pageCount={pageCount} onPage={(p) => jp.set({ page: p })} />
          </>
        )}
      </ExplorerFrame>
    </>
  )
}
