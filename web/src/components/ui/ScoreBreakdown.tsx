import type { ScoreComponents } from '../../api/client'
import { COMPONENT_LABEL } from '../../lib/fit'
import { pct } from '../../lib/format'

/** Horizontal bars explaining a score. Components that are null are listed as "not available". */
export function ScoreBreakdown({ components }: { components: ScoreComponents }) {
  const rows = Object.entries(components) as [keyof ScoreComponents, number | null | undefined][]
  return (
    <dl className="space-y-3">
      {rows.map(([k, v]) => (
        <div key={k}>
          <div className="mb-1 flex justify-between text-sm">
            <dt className="text-muted">{COMPONENT_LABEL[k] ?? k}</dt>
            <dd className="font-mono tabular-nums">{v == null ? 'n/a' : pct(v)}</dd>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-surface-2" role="presentation">
            {v != null && <div className="h-full rounded-full bg-brand" style={{ width: `${Math.round(v * 100)}%` }} />}
          </div>
        </div>
      ))}
    </dl>
  )
}
