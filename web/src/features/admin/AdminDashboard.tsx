import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { KeyRound, RefreshCw, Trophy } from 'lucide-react'
import { errorMessage, type AdminStats } from '../../api/client'
import { PageHeader } from '../../components/layout/PageHeader'
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBox, Skeleton } from '../../components/ui'
import { cn } from '../../lib/cn'
import { pct } from '../../lib/format'
import { DailyColumns, RateBar } from './charts'
import { isAuthError, useAdminStats } from './hooks'
import { benchmarkTables, cacheHitRate, formatMs, humanizeUptime, latencyRows, type BenchmarkTable, type LatencyRow } from './logic'

export function AdminDashboard() {
  const [auto, setAuto] = useState(false)
  const stats = useAdminStats(auto)
  const updated = stats.dataUpdatedAt ? new Date(stats.dataUpdatedAt).toLocaleTimeString() : null

  return (
    <>
      <PageHeader
        title="Admin"
        subtitle={updated ? `Feedback, traffic and benchmarks · updated ${updated}` : 'Feedback, traffic and benchmarks'}
        actions={
          <>
            <AutoRefreshSwitch on={auto} onChange={setAuto} />
            <Button variant="secondary" onClick={() => stats.refetch()} disabled={stats.isFetching} aria-label="Refresh stats">
              <RefreshCw className={cn('size-4', stats.isFetching && 'animate-spin')} aria-hidden />
              Refresh
            </Button>
          </>
        }
      />
      {stats.error && !stats.data ? (
        isAuthError(stats.error) ? (
          <KeyPrompt />
        ) : (
          <ErrorBox onRetry={() => stats.refetch()}>{errorMessage(stats.error)}</ErrorBox>
        )
      ) : stats.isPending ? (
        <LoadingState />
      ) : stats.data ? (
        <Content stats={stats.data} />
      ) : null}
    </>
  )
}

function AutoRefreshSwitch({ on, onChange }: { on: boolean; onChange: (v: boolean) => void }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      onClick={() => onChange(!on)}
      className="inline-flex h-10 items-center gap-2 rounded-lg px-3 text-sm font-medium text-ink hover:bg-surface-2"
    >
      <span className={cn('relative h-5 w-9 rounded-full transition', on ? 'bg-brand' : 'bg-line')} aria-hidden>
        <span className={cn('absolute top-0.5 size-4 rounded-full bg-surface shadow transition-all', on ? 'left-[1.125rem]' : 'left-0.5')} />
      </span>
      Auto-refresh (30 s)
    </button>
  )
}

function KeyPrompt() {
  return (
    <Card className="mx-auto max-w-xl">
      <div className="flex flex-col items-center px-6 py-12 text-center">
        <span className="mb-4 rounded-full bg-brand-soft p-3 text-brand">
          <KeyRound className="size-7" aria-hidden />
        </span>
        <h2 className="text-lg font-semibold">An admin API key is needed</h2>
        <p className="mt-2 max-w-md text-sm text-muted">
          This server only shows its dashboard to admins. Add an API key with admin rights in Settings, then come back to this page.
        </p>
        <Link
          to="/settings"
          className="mt-6 inline-flex h-10 items-center rounded-lg bg-brand px-4 text-sm font-medium text-brand-ink shadow-sm hover:opacity-90"
        >
          Open Settings
        </Link>
      </div>
    </Card>
  )
}

function LoadingState() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading stats">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {Array.from({ length: 7 }, (_, i) => (
          <Skeleton key={i} className={cn('h-24', i === 6 && 'col-span-2')} />
        ))}
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Skeleton className="h-64" />
        <Skeleton className="h-64" />
      </div>
      <Skeleton className="h-80" />
    </div>
  )
}

function Kpi({ label, value, hint, className, testId }: { label: string; value: ReactNode; hint?: ReactNode; className?: string; testId?: string }) {
  return (
    <Card className={cn('p-4', className)} data-testid={testId}>
      <dt className="text-xs font-medium text-muted">{label}</dt>
      <dd className="mt-1.5 font-mono text-2xl font-semibold tracking-tight tabular-nums">{value}</dd>
      {hint && <dd className="mt-1 text-xs text-muted">{hint}</dd>}
    </Card>
  )
}

function Content({ stats }: { stats: AdminStats }) {
  const hits = stats.rank_cache_hits ?? 0
  const misses = stats.rank_cache_misses ?? 0
  const hitRate = cacheHitRate(hits, misses)
  const engines = Object.entries(stats.feedback_by_engine ?? {}).sort((a, b) => b[1].total - a[1].total)
  const days = stats.feedback_last_7d ?? []
  const tables = benchmarkTables(stats)
  const latency = latencyRows(stats)
  const corpus = (stats.benchmarks as { corpus_distinct_jobs?: unknown } | null | undefined)?.corpus_distinct_jobs

  return (
    <div className="space-y-6">
      <section aria-labelledby="kpi-heading">
        <h2 id="kpi-heading" className="sr-only">
          Key numbers
        </h2>
        <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi label="Feedback" value={stats.feedback_total.toLocaleString()} hint="ratings received" testId="kpi-feedback" />
          <Kpi
            label="Thumbs-up rate"
            value={stats.thumbs_up_rate == null ? '–' : pct(stats.thumbs_up_rate)}
            hint="of all feedback"
            testId="kpi-thumbs"
          />
          <Kpi label="Requests" value={stats.requests_total.toLocaleString()} hint="since start" testId="kpi-requests" />
          <Kpi
            label="Rank cache hit rate"
            value={hitRate == null ? '–' : pct(hitRate, 1)}
            hint={`${hits.toLocaleString()} hits / ${(hits + misses).toLocaleString()} lookups`}
            testId="kpi-cache"
          />
          <Kpi label="Uptime" value={humanizeUptime(stats.uptime_s)} testId="kpi-uptime" />
          <Kpi label="Jobs indexed" value={(stats.total_jobs_indexed ?? 0).toLocaleString()} testId="kpi-jobs" />
          <Kpi
            label="Engines"
            className="col-span-2"
            testId="kpi-engines"
            value={
              stats.engines?.length ? (
                <span className="flex flex-wrap gap-1.5 font-sans">
                  {stats.engines.map((e) => (
                    <Badge key={e} className="text-sm text-ink">
                      {e}
                    </Badge>
                  ))}
                </span>
              ) : (
                '–'
              )
            }
          />
        </dl>
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Feedback by engine" subtitle="Ratings and share of thumbs up" />
          <div className="p-5">
            {engines.length ? (
              <ul className="space-y-4">
                {engines.map(([name, f]) => (
                  <li key={name}>
                    <div className="mb-1.5 flex items-baseline justify-between gap-2 text-sm">
                      <span className="font-medium">{name}</span>
                      <span className="text-xs text-muted">
                        {f.total.toLocaleString()} {f.total === 1 ? 'rating' : 'ratings'}
                      </span>
                    </div>
                    <RateBar rate={f.up_rate} />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted">No feedback yet.</p>
            )}
          </div>
        </Card>
        <Card>
          <CardHeader title="Feedback, last 7 days" subtitle="Rows recorded per day" />
          <div className="p-5">
            {days.length ? <DailyColumns days={days} /> : <p className="text-sm text-muted">No feedback in the last 7 days.</p>}
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Benchmarks"
          subtitle={`Offline ranking quality per engine${typeof corpus === 'number' ? ` on ${corpus.toLocaleString()} distinct jobs` : ''}`}
        />
        <div className="space-y-8 p-5">
          {tables.length || latency.length ? (
            <>
              {tables.map((t) => (
                <BenchmarkTableView key={t.key} table={t} />
              ))}
              {latency.length > 0 && <LatencyTable rows={latency} />}
              <p className="text-xs text-muted">
                Values in brackets are 95% confidence intervals. &ldquo;vs tfidf&rdquo; is the difference from the tfidf engine: an
                interval that includes 0 means no clear difference. <Trophy className="inline size-3.5 align-[-2px]" aria-hidden /> marks
                the best engine per metric (highest mean; lowest latency).
              </p>
            </>
          ) : (
            <EmptyState title="No benchmark results">Run the benchmark script on the server to fill this in.</EmptyState>
          )}
        </div>
      </Card>
    </div>
  )
}

function BestCell({ best, children }: { best: boolean; children: ReactNode }) {
  return (
    <td
      className={cn(
        'whitespace-nowrap px-3 py-2 text-right font-mono tabular-nums',
        best && 'bg-fit-strong-soft font-semibold text-fit-strong',
      )}
    >
      {best && (
        <>
          <Trophy className="mr-1 inline size-3.5 align-[-2px]" aria-hidden />
          <span className="sr-only">Best: </span>
        </>
      )}
      {children}
    </td>
  )
}

function BenchmarkTableView({ table }: { table: BenchmarkTable }) {
  return (
    <section aria-labelledby={`bm-${table.key}`}>
      <h3 id={`bm-${table.key}`} className="text-sm font-semibold">
        {table.label}
        {table.queries != null && <span className="ml-2 font-normal text-muted">{table.queries.toLocaleString()} queries</span>}
      </h3>
      <div className="mt-2 overflow-x-auto rounded-lg border border-line">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">{table.label}: metrics per engine</caption>
          <thead className="bg-surface-2 text-xs text-muted">
            <tr>
              <th scope="col" className="sticky left-0 bg-surface-2 px-3 py-2 text-left font-medium">
                Engine
              </th>
              {table.metrics.map((m) => (
                <th key={m.key} scope="col" className="px-3 py-2 text-right font-medium whitespace-nowrap">
                  {m.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {table.engines.map((e) => (
              <tr key={e}>
                <th scope="row" className="sticky left-0 bg-surface px-3 py-2 text-left font-medium">
                  {e}
                </th>
                {table.metrics.map((m) => (
                  <BestCell key={m.key} best={table.best[m.key] === e}>
                    {table.cells[e]?.[m.key] ?? <span className="text-muted">–</span>}
                  </BestCell>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function LatencyTable({ rows }: { rows: LatencyRow[] }) {
  const lowest = (k: 'p50' | 'p95') =>
    rows.filter((r) => r[k] != null).reduce<LatencyRow | null>((a, r) => (!a || (r[k] as number) < (a[k] as number) ? r : a), null)?.engine
  const best = { p50: rows.length > 1 ? lowest('p50') : undefined, p95: rows.length > 1 ? lowest('p95') : undefined }
  return (
    <section aria-labelledby="bm-latency">
      <h3 id="bm-latency" className="text-sm font-semibold">
        Rank latency <span className="ml-2 font-normal text-muted">end-to-end /rank, milliseconds</span>
      </h3>
      <div className="mt-2 overflow-x-auto rounded-lg border border-line sm:max-w-md">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">Rank latency per engine</caption>
          <thead className="bg-surface-2 text-xs text-muted">
            <tr>
              <th scope="col" className="px-3 py-2 text-left font-medium">
                Engine
              </th>
              <th scope="col" className="px-3 py-2 text-right font-medium">
                p50
              </th>
              <th scope="col" className="px-3 py-2 text-right font-medium">
                p95
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((r) => (
              <tr key={r.engine}>
                <th scope="row" className="px-3 py-2 text-left font-medium">
                  {r.engine}
                </th>
                <BestCell best={best.p50 === r.engine}>{formatMs(r.p50)}</BestCell>
                <BestCell best={best.p95 === r.engine}>{formatMs(r.p95)}</BestCell>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
