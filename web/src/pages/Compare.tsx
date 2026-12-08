import { useMemo, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useQueries, useQueryClient } from '@tanstack/react-query'
import { Columns3, X } from 'lucide-react'
import { api, unwrap, type JobDetail } from '../api/client'
import { PageHeader } from '../components/layout/PageHeader'
import { EmptyState, FitBadge, Skeleton, SkillList } from '../components/ui'
import { ExperienceHint } from '../features/jobs/experience'
import { compareStore, findRankedInCache, useProfileRequest } from '../features/jobs/hooks'
import { linkButton } from '../features/jobs/linkButton'
import { experienceFit } from '../features/jobs/experienceText'
import type { ExperienceFit } from '../features/jobs/types'
import { snapshotOf, useShortlist, type SavedJob } from '../features/shortlist/store'
import { years } from '../lib/format'
import { useProfile } from '../state/profile'

const MAX = 3
const lc = (s: string) => s.toLowerCase()

interface Column {
  id: string
  snap: SavedJob | null
  detail: JobDetail | undefined
  loading: boolean
  exp: ExperienceFit | null
  skills: string[]
}

export default function ComparePage() {
  const [sp, setSp] = useSearchParams()
  const ids = useMemo(
    () => [...new Set((sp.get('ids') ?? '').split(',').map((s) => s.trim()).filter(Boolean))].slice(0, MAX),
    [sp],
  )
  const shortlist = useShortlist()
  const { profile } = useProfile()
  const qc = useQueryClient()
  const profileReq = useProfileRequest()

  const details = useQueries({
    queries: ids.map((id) => ({
      queryKey: ['job', id],
      queryFn: async ({ signal }: { signal: AbortSignal }) => unwrap(await api.GET('/jobs/{job_id}', { params: { path: { job_id: id } }, signal })),
      staleTime: 5 * 60_000,
      retry: false,
    })),
  })

  const columns: Column[] = ids.map((id, i) => {
    const cached = findRankedInCache(qc, id, profileReq)
    const snap = shortlist.get(id) ?? compareStore.get().find((j) => j.job_id === id) ?? (cached ? snapshotOf(cached.job) : null)
    const detail = details[i]?.data
    const raw = detail?.experience ?? snap?.experience ?? cached?.job.experience
    const skills = [...new Set([...(snap?.matched_skills ?? []), ...(snap?.missing_skills ?? []), ...(detail?.skills ?? [])])]
    return { id, snap, detail, loading: !!details[i]?.isLoading, exp: experienceFit(raw, profile?.experienceYears, cached?.job.fit?.experience), skills }
  })

  const removeColumn = (id: string) => {
    const next = ids.filter((x) => x !== id)
    setSp(next.length ? { ids: next.join(',') } : {})
  }

  if (ids.length < 2) {
    return (
      <>
        <PageHeader title="Compare" />
        <EmptyState
          icon={<Columns3 className="size-8" aria-hidden />}
          title="Pick at least two jobs to compare"
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Link to="/shortlist" className={linkButton()}>
                Go to shortlist
              </Link>
              <Link to="/jobs" className={linkButton('secondary')}>
                Browse jobs
              </Link>
            </div>
          }
        >
          Tick Compare on up to {MAX} job cards, or select saved jobs on your shortlist.
        </EmptyState>
      </>
    )
  }

  const titleOf = (c: Column) => c.snap?.title ?? c.detail?.title ?? 'Unknown job'
  const fullNameOf = (c: Column) => {
    const company = c.snap?.company ?? c.detail?.company
    return company ? `${titleOf(c)} at ${company}` : titleOf(c)
  }
  const others = (c: Column) => new Set(columns.filter((o) => o.id !== c.id).flatMap((o) => o.skills.map(lc)))
  const cell = (c: Column, content: ReactNode) => (c.loading && content == null ? <Skeleton className="h-5 w-24" /> : (content ?? <span className="text-muted">—</span>))
  const scored = columns.some((c) => c.snap?.fit_band)

  const rows: { label: string; render: (c: Column) => ReactNode }[] = [
    { label: 'Fit', render: (c) => (c.snap?.fit_band ? <FitBadge band={c.snap.fit_band} score={c.snap.score ?? undefined} size="sm" /> : <span className="text-sm text-muted">Not scored</span>) },
    { label: 'Score', render: (c) => (c.snap?.score != null ? <span className="font-mono tabular-nums">{c.snap.score.toFixed(1)}</span> : null) },
    { label: 'Company', render: (c) => cell(c, c.snap?.company ?? c.detail?.company) },
    { label: 'Location', render: (c) => cell(c, c.snap?.location ?? c.detail?.location) },
    { label: 'Role', render: (c) => cell(c, c.snap?.role ?? c.detail?.role) },
    {
      label: 'Experience',
      render: (c) =>
        cell(
          c,
          c.detail?.experience || c.snap?.experience || c.exp ? (
            <div className="space-y-1">
              <p>{c.detail?.experience ?? c.snap?.experience ?? '—'}</p>
              {profile?.experienceYears != null && <p className="text-xs text-muted">You: {years(profile.experienceYears)}</p>}
              {c.exp && c.exp.status !== 'unknown' && <ExperienceHint fit={c.exp} />}
            </div>
          ) : null,
        ),
    },
    ...(scored
      ? [
          { label: 'Skills you have', render: (c: Column) => <SkillList skills={c.snap?.matched_skills ?? []} kind="matched" /> },
          { label: 'Skills missing', render: (c: Column) => <SkillList skills={c.snap?.missing_skills ?? []} kind="missing" /> },
        ]
      : []),
    {
      label: 'Only in this job',
      render: (c) => {
        if (c.loading && !c.skills.length) return <Skeleton className="h-5 w-32" />
        const o = others(c)
        return <SkillList skills={c.skills.filter((s) => !o.has(lc(s)))} empty="No unique skills" />
      },
    },
  ]

  return (
    <>
      <PageHeader
        title="Compare"
        subtitle={`${ids.length} jobs side by side`}
        actions={
          <Link to="/shortlist" className={linkButton('secondary')}>
            Back to shortlist
          </Link>
        }
      />
      <div className="overflow-x-auto rounded-[var(--radius-card)] border border-line bg-surface shadow-[var(--shadow-card)]">
        <table className="w-full min-w-[600px] table-fixed border-collapse text-sm">
          <caption className="sr-only">Comparison of {ids.length} jobs</caption>
          <colgroup>
            <col className="w-24 sm:w-40" />
            {columns.map((c) => (
              <col key={c.id} />
            ))}
          </colgroup>
          <thead>
            <tr className="border-b border-line">
              <td className="sticky left-0 z-10 bg-surface-2" />
              {columns.map((c) => (
                <th key={c.id} scope="col" className="p-3 text-left align-top font-normal sm:p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <Link to={`/jobs/${encodeURIComponent(c.id)}`} className="text-base font-semibold leading-snug hover:text-brand hover:underline">
                        {c.loading && !c.snap ? <Skeleton className="h-5 w-36" /> : titleOf(c)}
                      </Link>
                    </div>
                    <button
                      type="button"
                      onClick={() => removeColumn(c.id)}
                      className="-mr-1 -mt-1 shrink-0 rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-ink"
                      aria-label={`Remove ${fullNameOf(c)} from comparison`}
                    >
                      <X className="size-4" aria-hidden />
                    </button>
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label} className="border-b border-line last:border-0">
                <th scope="row" className="sticky left-0 z-10 bg-surface-2 p-3 text-left align-top text-xs font-semibold uppercase tracking-wide text-muted sm:p-4">
                  {r.label}
                </th>
                {columns.map((c) => (
                  <td key={c.id} className="p-3 align-top sm:p-4">
                    {r.render(c)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!scored && (
        <p className="mt-3 text-sm text-muted">
          <Link to="/" className="font-medium text-brand hover:underline">
            Add your resume
          </Link>{' '}
          to compare your fit and skill gaps too.
        </p>
      )}
    </>
  )
}
