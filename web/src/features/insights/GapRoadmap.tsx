import { Link } from 'react-router'
import { Check, PartyPopper, TrendingUp } from 'lucide-react'
import type { SkillGap } from '../../api/client'
import { Button, Card, CardHeader, EmptyState, ErrorBox, Skeleton } from '../../components/ui'
import { cn } from '../../lib/cn'
import { pct, plural } from '../../lib/format'
import { errorMessage } from '../../api/client'
import { buildHeadline, headlineText, MAX_WHAT_IF } from './logic'

interface Props {
  gaps: SkillGap[]
  analyzed: number
  loading: boolean
  error: unknown
  onRetry: () => void
  refreshing: boolean
  ticked: string[]
  onToggle: (skill: string) => void
  onKnow: (skill: string) => void
  jobTitles: Map<string, string>
}

export function GapRoadmap({ gaps, analyzed, loading, error, onRetry, refreshing, ticked, onToggle, onKnow, jobTitles }: Props) {
  const headline = buildHeadline(gaps, analyzed)
  const full = ticked.length >= MAX_WHAT_IF
  const maxUnlocks = Math.max(1, ...gaps.map((g) => g.unlocks))

  return (
    <Card aria-busy={loading || refreshing || undefined}>
      <CardHeader
        title="Skill-gap roadmap"
        subtitle={analyzed ? `Skills your top ${analyzed} matches ask for that your profile doesn't show yet` : 'Skills your top matches ask for'}
      />
      <div className="p-5">
        {error ? (
          <ErrorBox onRetry={onRetry}>{errorMessage(error)}</ErrorBox>
        ) : loading ? (
          <div className="space-y-4" aria-label="Loading skill gaps">
            <Skeleton className="h-6 w-3/4" />
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-20 w-full" />
            ))}
          </div>
        ) : gaps.length === 0 ? (
          <EmptyState icon={<PartyPopper className="size-8" aria-hidden />} title="No skill gaps in your top matches">
            Your profile already covers the skills your best-matching jobs ask for. Nice work.
          </EmptyState>
        ) : (
          <>
            {headline && (
              <p className="mb-5 flex items-start gap-3 rounded-lg bg-brand-soft px-4 py-3 text-sm font-medium text-ink sm:text-base" data-testid="gap-headline">
                <TrendingUp className="mt-0.5 size-5 shrink-0 text-brand" aria-hidden />
                <span>{headlineText(headline)}.</span>
              </p>
            )}
            <p className="mb-3 text-xs text-muted" id="whatif-hint">
              Tick up to {MAX_WHAT_IF} skills to preview them in the simulator below.
              {full && <span className="font-medium text-ink"> Limit reached: untick one to choose another.</span>}
            </p>
            <ol className="divide-y divide-line" aria-label="Skill gaps, most useful first">
              {gaps.map((g, i) => {
                const checked = ticked.includes(g.skill)
                const id = `gap-${i}`
                return (
                  <li key={g.skill} className="grid gap-3 py-4 first:pt-0 last:pb-0 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
                    <div className="min-w-0">
                      <div className="flex items-baseline gap-2">
                        <span className="w-5 shrink-0 text-right font-mono text-xs text-muted tabular-nums">{i + 1}</span>
                        <h3 className="min-w-0 truncate font-semibold" title={g.skill}>
                          {g.skill}
                        </h3>
                      </div>
                      <div className="mt-2 space-y-1.5 pl-7">
                        <Bar
                          label="Improves fit for"
                          value={`${plural(g.unlocks, 'job')}`}
                          fraction={g.unlocks / maxUnlocks}
                          className="bg-brand"
                        />
                        <Bar
                          label="Asked for by"
                          value={`${pct(g.share)} of jobs (${g.job_count})`}
                          fraction={g.share}
                          className="bg-fit-partial"
                        />
                        {!!g.example_job_ids?.length && (
                          <p className="pt-0.5 text-xs text-muted">
                            <span className="mr-1">e.g.</span>
                            {g.example_job_ids.slice(0, 3).map((jid, k) => (
                              <span key={jid}>
                                {k > 0 && <span aria-hidden>, </span>}
                                <Link to={`/jobs/${jid}`} className="font-medium text-brand underline-offset-2 hover:underline">
                                  {jobTitles.get(jid) ?? `Example job ${k + 1}`}
                                </Link>
                              </span>
                            ))}
                          </p>
                        )}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 pl-7 sm:flex-col sm:items-end sm:pl-0">
                      <label
                        htmlFor={id}
                        className={cn(
                          'inline-flex h-8 cursor-pointer select-none items-center gap-2 rounded-lg border px-3 text-sm',
                          checked ? 'border-brand bg-brand-soft text-ink' : 'border-line text-ink hover:bg-surface-2',
                          !checked && full && 'cursor-not-allowed opacity-50',
                        )}
                      >
                        <input
                          id={id}
                          type="checkbox"
                          className="size-4 accent-brand"
                          checked={checked}
                          disabled={!checked && full}
                          onChange={() => onToggle(g.skill)}
                          aria-describedby="whatif-hint"
                        />
                        What if I learn this?
                      </label>
                      <Button variant="ghost" size="sm" onClick={() => onKnow(g.skill)} aria-label={`I know ${g.skill}`}>
                        <Check className="size-4" aria-hidden />I know this
                      </Button>
                    </div>
                  </li>
                )
              })}
            </ol>
          </>
        )}
      </div>
    </Card>
  )
}

/** A labelled horizontal bar; the value is always printed as text. */
function Bar({ label, value, fraction, className }: { label: string; value: string; fraction: number; className: string }) {
  const w = Math.max(0, Math.min(1, fraction)) * 100
  return (
    <div className="grid grid-cols-[6.5rem_minmax(0,1fr)] items-center gap-x-3 text-xs sm:grid-cols-[7.5rem_minmax(0,1fr)_9.5rem]">
      <span className="text-muted">{label}</span>
      <span className="h-2 overflow-hidden rounded-full bg-surface-2" role="presentation">
        <span className={cn('block h-full rounded-full', className)} style={{ width: `${w}%` }} />
      </span>
      <span className="col-start-2 font-mono tabular-nums text-ink sm:col-start-3">{value}</span>
    </div>
  )
}
