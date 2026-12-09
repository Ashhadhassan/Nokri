import { Link } from 'react-router'
import { ArrowDownRight, ArrowRight, ArrowUpRight, FlaskConical, Loader2, Plus } from 'lucide-react'
import type { FitBand, RankResponse } from '../../api/client'
import { errorMessage } from '../../api/client'
import { Button, Card, CardHeader, ErrorBox, FitBadge, Skeleton, SkillChip } from '../../components/ui'
import { cn } from '../../lib/cn'
import { FIT_BANDS, FIT_CLASS, FIT_LABEL } from '../../lib/fit'
import { bandCounts, bandDeltas, jobChanges, signed, type BandCounts } from './logic'

interface QueryLike {
  data?: RankResponse
  error: unknown
  isPending: boolean
  isFetching: boolean
  refetch: () => unknown
}

interface Props {
  ticked: string[]
  onUntick: (skill: string) => void
  onApply: () => void
  before: QueryLike
  after: QueryLike
  active: boolean
  /** True while ticks are still settling (debounce). */
  settling: boolean
}

const SHORT: Record<FitBand, string> = { strong: 'Strong', good: 'Good', partial: 'Partial', weak: 'Weak' }

export function WhatIfSimulator({ ticked, onUntick, onApply, before, after, active, settling }: Props) {
  const beforeJobs = before.data?.jobs ?? []
  const afterJobs = active ? after.data?.jobs : undefined
  const now = bandCounts(beforeJobs)
  const next = afterJobs ? bandCounts(afterJobs) : null
  const deltas = next ? bandDeltas(now, next) : null
  const changes = jobChanges(beforeJobs, afterJobs)
  const updating = active && (settling || after.isFetching)
  const total = beforeJobs.length

  return (
    <Card>
      <CardHeader
        title="What-if simulator"
        subtitle={total ? `How your top ${total} matches would change with new skills` : 'How your top matches would change with new skills'}
      />
      <div className="space-y-6 p-5">
        <div className="flex flex-wrap items-center gap-2">
          {ticked.length ? (
            <>
              <span className="text-sm text-muted">If I learn:</span>
              {ticked.map((s) => (
                <SkillChip key={s} skill={s} onRemove={() => onUntick(s)} />
              ))}
            </>
          ) : (
            <p className="flex items-center gap-2 text-sm text-muted">
              <FlaskConical className="size-4 shrink-0" aria-hidden />
              Tick &ldquo;What if I learn this?&rdquo; on a skill above to preview its effect.
            </p>
          )}
          <span aria-live="polite" className="ml-auto inline-flex items-center gap-1.5 text-xs text-muted">
            {updating && (
              <>
                <Loader2 className="size-3.5 animate-spin" aria-hidden />
                Updating…
              </>
            )}
          </span>
        </div>

        {before.error ? (
          <ErrorBox onRetry={() => before.refetch()}>{errorMessage(before.error)}</ErrorBox>
        ) : before.isPending ? (
          <div className="space-y-3" aria-label="Loading your current matches">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {FIT_BANDS.map((b) => (
                <Skeleton key={b} className="h-24" />
              ))}
            </div>
            <Skeleton className="h-48 w-full" />
          </div>
        ) : (
          <div className={cn('space-y-6 transition-opacity', updating && 'opacity-70')}>
            {active && after.error ? <ErrorBox onRetry={() => after.refetch()}>{errorMessage(after.error)}</ErrorBox> : null}
            <BandTiles now={now} next={next} deltas={deltas} />
            <StackedBars now={now} next={next} total={total} />
            <JobChangeList changes={changes} showAfter={!!afterJobs} />
            {ticked.length > 0 && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-surface-2 px-4 py-3">
                <p className="text-sm text-muted">Already know these, or done learning? Add them so every page uses them.</p>
                <Button onClick={onApply}>
                  <Plus className="size-4" aria-hidden />
                  Add these skills to my profile
                </Button>
              </div>
            )}
          </div>
        )}
      </div>
    </Card>
  )
}

function BandTiles({ now, next, deltas }: { now: BandCounts; next: BandCounts | null; deltas: BandCounts | null }) {
  return (
    <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4" aria-label="Jobs per fit band">
      {FIT_BANDS.map((b) => {
        const d = deltas?.[b] ?? 0
        // More strong/good jobs or fewer weak ones is good news; partial can move either way, so stays neutral.
        const tone = b === 'partial' || d === 0 ? 0 : (b === 'weak' ? -d : d) > 0 ? 1 : -1
        return (
          <li key={b} className={cn('rounded-xl border border-line p-3', FIT_CLASS[b].bg)} data-testid={`band-${b}`}>
            <p className={cn('text-xs font-semibold', FIT_CLASS[b].text)}>{FIT_LABEL[b]}</p>
            <p className="mt-1 flex items-baseline gap-2">
              <span className="font-mono text-2xl font-semibold tabular-nums text-ink">{next ? next[b] : now[b]}</span>
              {deltas && (
                <span
                  className={cn(
                    'rounded-full px-1.5 py-0.5 font-mono text-xs font-semibold tabular-nums',
                    'bg-surface',
                    tone === 0 ? 'text-muted' : tone > 0 ? 'text-fit-strong' : 'text-fit-weak',
                  )}
                >
                  {signed(d)} {SHORT[b]}
                </span>
              )}
            </p>
            <p className="mt-0.5 text-xs text-muted">{next ? `was ${now[b]}` : 'right now'}</p>
          </li>
        )
      })}
    </ul>
  )
}

function StackedBars({ now, next, total }: { now: BandCounts; next: BandCounts | null; total: number }) {
  if (!total) return null
  const describe = (c: BandCounts) => FIT_BANDS.map((b) => `${c[b]} ${SHORT[b].toLowerCase()}`).join(', ')
  const label = next ? `Fit bands now: ${describe(now)}. With the new skills: ${describe(next)}.` : `Fit bands now: ${describe(now)}.`
  const rows: [string, BandCounts][] = next ? [['Now', now], ['After', next]] : [['Now', now]]
  return (
    <div role="img" aria-label={label} className="space-y-2">
      {rows.map(([name, c]) => (
        <div key={name} className="grid grid-cols-[3.5rem_minmax(0,1fr)] items-center gap-3 text-xs">
          <span className="text-muted">{name}</span>
          <div className="flex h-5 overflow-hidden rounded-md bg-surface-2">
            {FIT_BANDS.filter((b) => c[b] > 0).map((b) => (
              <div
                key={b}
                className={cn('flex h-full items-center justify-center font-mono text-[11px] font-semibold text-surface', FIT_CLASS[b].bar)}
                style={{ width: `${(c[b] / total) * 100}%` }}
                title={`${FIT_LABEL[b]}: ${c[b]}`}
              >
                {c[b] / total >= 0.08 ? c[b] : ''}
              </div>
            ))}
          </div>
        </div>
      ))}
      <ul className="flex flex-wrap gap-x-4 gap-y-1 pl-[4.25rem] text-xs text-muted" aria-hidden>
        {FIT_BANDS.map((b) => (
          <li key={b} className="inline-flex items-center gap-1.5">
            <span className={cn('size-2.5 rounded-sm', FIT_CLASS[b].bar)} />
            {SHORT[b]}
          </li>
        ))}
      </ul>
    </div>
  )
}

function JobChangeList({ changes, showAfter }: { changes: ReturnType<typeof jobChanges>; showAfter: boolean }) {
  if (!changes.length) return null
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold">Your top {changes.length} jobs</h3>
      <ol className="divide-y divide-line rounded-xl border border-line">
        {changes.map((c) => {
          const Arrow = c.direction > 0 ? ArrowUpRight : c.direction < 0 ? ArrowDownRight : ArrowRight
          const change =
            !showAfter || !c.after
              ? ''
              : c.direction === 0
                ? `stays ${SHORT[c.before]}`
                : `${c.direction > 0 ? 'improves' : 'drops'} from ${SHORT[c.before]} to ${SHORT[c.after]}`
          return (
            <li key={c.job.job_id} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2.5 sm:flex-nowrap">
              <span className="w-6 shrink-0 text-right font-mono text-xs text-muted tabular-nums">{c.beforeRank}</span>
              <div className="min-w-0 flex-1 basis-48">
                <Link to={`/jobs/${c.job.job_id}`} className="block truncate text-sm font-medium hover:text-brand hover:underline">
                  {c.job.title}
                </Link>
                <p className="truncate text-xs text-muted">
                  {[c.job.company, c.job.location].filter(Boolean).join(' · ')}
                  {showAfter && c.afterRank != null && c.afterRank !== c.beforeRank && (
                    <span className="ml-1 font-mono">
                      (#{c.beforeRank} → #{c.afterRank})
                    </span>
                  )}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-1.5 pl-9 sm:pl-0">
                <FitBadge band={c.before} size="sm" />
                {showAfter && (
                  <>
                    <Arrow
                      className={cn('size-4', c.direction > 0 ? 'text-fit-strong' : c.direction < 0 ? 'text-fit-weak' : 'text-muted')}
                      aria-hidden
                    />
                    {c.after ? <FitBadge band={c.after} size="sm" /> : <span className="text-xs text-muted">not in top 25</span>}
                  </>
                )}
                {change && <span className="sr-only">{change}</span>}
              </div>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
