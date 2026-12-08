/** Dependency-free charts for the admin dashboard: plain SVG/CSS with text values and a screen-reader summary. */
import { cn } from '../../lib/cn'
import { pct } from '../../lib/format'
import { niceAxis } from './logic'

function dayLabel(iso: string): { short: string; long: string } {
  const d = new Date(`${iso}T00:00:00Z`)
  if (Number.isNaN(d.getTime())) return { short: iso, long: iso }
  const wd = d.toLocaleDateString('en-GB', { weekday: 'short', timeZone: 'UTC' })
  const dm = d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })
  return { short: `${wd} ${d.getUTCDate()}`, long: `${wd} ${dm}` }
}

/** Column chart of feedback rows per day, with a y axis, date labels and value labels. */
export function DailyColumns({ days }: { days: { value: string; count: number }[] }) {
  const max = Math.max(0, ...days.map((d) => d.count))
  const { top, step } = niceAxis(max)
  const ticks: number[] = []
  for (let t = 0; t <= top; t += step) ticks.push(t)
  const total = days.reduce((n, d) => n + d.count, 0)
  const peak = days.reduce((a, d) => (d.count > a.count ? d : a), days[0] ?? { value: '', count: 0 })
  const summary =
    `Feedback per day, last ${days.length} days: ` +
    days.map((d) => `${dayLabel(d.value).long}: ${d.count}`).join(', ') +
    `. Total ${total}${peak && peak.count > 0 ? `, peak ${peak.count} on ${dayLabel(peak.value).long}` : ''}.`
  const W = 100
  const slot = W / Math.max(1, days.length)

  return (
    <figure className="m-0">
      <div role="img" aria-label={summary}>
        <div className="grid grid-cols-[2.25rem_minmax(0,1fr)] gap-x-2">
          <span className="col-start-2 mb-1 text-[11px] text-muted">Feedback rows</span>
          {/* y axis labels */}
          <div className="relative h-44 font-mono text-[11px] text-muted tabular-nums" aria-hidden>
            {ticks.map((t) => (
              <span key={t} className="absolute right-0 -translate-y-1/2" style={{ top: `${100 - (t / top) * 100}%` }}>
                {t}
              </span>
            ))}
          </div>
          {/* plot */}
          <div className="relative h-44" aria-hidden>
            <svg className="absolute inset-0 size-full overflow-visible" viewBox={`0 0 ${W} 100`} preserveAspectRatio="none">
              {ticks.map((t) => (
                <line
                  key={t}
                  x1={0}
                  x2={W}
                  y1={100 - (t / top) * 100}
                  y2={100 - (t / top) * 100}
                  className={t === 0 ? 'stroke-muted' : 'stroke-line'}
                  strokeWidth={1}
                  vectorEffect="non-scaling-stroke"
                />
              ))}
              {days.map((d, i) => {
                const h = (d.count / top) * 100
                return <rect key={d.value} x={i * slot + slot * 0.2} width={slot * 0.6} y={100 - h} height={h} rx={0.8} className="fill-brand" />
              })}
            </svg>
            {days.map((d, i) => (
              <span
                key={d.value}
                className="absolute -translate-x-1/2 -translate-y-full pb-0.5 font-mono text-[11px] font-semibold text-ink tabular-nums"
                style={{ left: `${(i + 0.5) * slot}%`, top: `${100 - (d.count / top) * 100}%` }}
              >
                {d.count}
              </span>
            ))}
          </div>
          {/* x axis labels */}
          <div className="col-start-2 mt-1.5 grid text-center text-[11px] text-muted" style={{ gridTemplateColumns: `repeat(${days.length}, minmax(0, 1fr))` }} aria-hidden>
            {days.map((d) => (
              <span key={d.value} className="truncate">
                {dayLabel(d.value).short}
              </span>
            ))}
          </div>
          <span className="col-start-2 mt-0.5 text-center text-[11px] text-muted" aria-hidden>
            Day (UTC)
          </span>
        </div>
      </div>
      <figcaption className="sr-only">
        <table>
          <caption>Feedback rows per day</caption>
          <thead>
            <tr>
              <th scope="col">Date</th>
              <th scope="col">Rows</th>
            </tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d.value}>
                <td>{d.value}</td>
                <td>{d.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </figcaption>
    </figure>
  )
}

/** Horizontal percentage bar with the value printed next to it. */
export function RateBar({ rate, className }: { rate: number | null | undefined; className?: string }) {
  const w = rate == null ? 0 : Math.max(0, Math.min(1, rate)) * 100
  return (
    <div className="flex items-center gap-3">
      <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-surface-2" role="presentation">
        <div className={cn('h-full rounded-full', className ?? 'bg-fit-strong')} style={{ width: `${w}%` }} />
      </div>
      <span className="w-11 text-right font-mono text-sm tabular-nums">{rate == null ? '–' : pct(rate)}</span>
    </div>
  )
}
