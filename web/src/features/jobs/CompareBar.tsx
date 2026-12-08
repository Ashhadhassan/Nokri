import { Link } from 'react-router'
import { Columns3, X } from 'lucide-react'
import { COMPARE_MAX, useCompareSelection } from './hooks'

/** Sticky bar at the bottom of the results once jobs are picked for comparison. */
export function CompareBar() {
  const { items, clear } = useCompareSelection()
  if (!items.length) return null
  const ids = items.map((j) => j.job_id).join(',')
  return (
    <div className="pointer-events-none sticky bottom-4 z-30 flex justify-center print:hidden">
      <div
        role="region"
        aria-label="Compare selection"
        className="pointer-events-auto flex items-center gap-3 rounded-full border border-line bg-surface py-1.5 pl-4 pr-1.5 shadow-lg"
      >
        <span className="text-sm text-muted">
          {items.length < 2 ? 'Pick 1 more job to compare' : `${items.length} of ${COMPARE_MAX} selected`}
        </span>
        <button type="button" onClick={clear} className="rounded-full p-1.5 text-muted hover:bg-surface-2 hover:text-ink" aria-label="Clear compare selection">
          <X className="size-4" aria-hidden />
        </button>
        {items.length >= 2 && (
          <Link
            to={`/compare?ids=${encodeURIComponent(ids)}`}
            className="inline-flex h-9 items-center gap-1.5 rounded-full bg-brand px-4 text-sm font-semibold text-brand-ink hover:opacity-90"
          >
            <Columns3 className="size-4" aria-hidden />
            Compare ({items.length})
          </Link>
        )}
      </div>
    </div>
  )
}
