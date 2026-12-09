import { useId, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { Bookmark, Building2, Check, Columns3, FileDown, MapPin, Printer, Trash2, X } from 'lucide-react'
import { PageHeader } from '../components/layout/PageHeader'
import { Button, EmptyState, FitBadge, SkillList, Textarea, useToast } from '../components/ui'
import { linkButton } from '../features/jobs/linkButton'
import { downloadCsv, shortlistToCsv, useShortlist, type SavedJob } from '../features/shortlist/store'
import { cn } from '../lib/cn'
import { plural } from '../lib/format'

const MAX_COMPARE = 3

/*
 * Print ("Export PDF"): utilities on the page root hide the app header, footer and skip
 * link while printing, so only the shortlist goes to paper. Controls carry print:hidden.
 */
const PRINT_ROOT = cn(
  // Paper is white: print with the light theme's token values even in dark mode.
  'print:[--ink:#14161f] print:[--muted:#5d6376] print:[--surface:#fff] print:[--surface-2:#f1f2f6] print:[--line:#e3e5ec]',
  'print:[--brand:#4f46e5] print:[--fit-strong:#0f7a4a] print:[--fit-strong-soft:#def5e9] print:[--fit-good:#1d6fd1] print:[--fit-good-soft:#e1eefc]',
  'print:[--fit-partial:#a35c00] print:[--fit-partial-soft:#fdf0dc] print:[--fit-weak:#b4233a] print:[--fit-weak-soft:#fbe3e7]',
  '[body:has(&)]:print:bg-white print:text-ink',
  '[body:has(&)_header]:print:hidden',
  '[body:has(&)_footer]:print:hidden',
  '[body:has(&)_a[href="#main"]]:print:hidden',
  '[body:has(&)_main]:print:p-0',
  '[body:has(&)_main]:print:max-w-none',
)

function SavedJobItem({
  job,
  selected,
  selectDisabled,
  onSelect,
  onRemove,
  onNote,
}: {
  job: SavedJob
  selected: boolean
  selectDisabled: boolean
  onSelect: () => void
  onRemove: () => void
  onNote: (note: string) => void
}) {
  const titleId = useId()
  const savedOn = new Date(job.saved_at)
  const name = job.company ? `${job.title} at ${job.company}` : job.title
  return (
    <article
      aria-labelledby={titleId}
      className={cn(
        'rounded-[var(--radius-card)] border bg-surface p-4 shadow-[var(--shadow-card)] transition sm:p-5',
        'print:break-inside-avoid print:rounded-none print:border-0 print:border-b print:border-line print:px-0 print:shadow-none',
        selected ? 'border-brand/60 ring-1 ring-brand/30' : 'border-line',
      )}
    >
      <div className="flex items-start gap-3">
        <input
          type="checkbox"
          checked={selected}
          disabled={selectDisabled}
          onChange={onSelect}
          aria-label={`Select ${name} to compare`}
          title={selectDisabled ? `You can compare up to ${MAX_COMPARE} jobs` : undefined}
          className="mt-1.5 size-4 shrink-0 accent-[var(--brand)] print:hidden"
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h2 id={titleId} className="text-base font-semibold leading-snug sm:text-lg">
                <Link to={`/jobs/${encodeURIComponent(job.job_id)}`} className="hover:text-brand hover:underline">
                  {job.title}
                </Link>
              </h2>
              <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-sm text-muted">
                <span className="inline-flex items-center gap-1">
                  <Building2 className="size-3.5" aria-hidden />
                  {job.company || 'Unknown company'}
                </span>
                <span className="inline-flex items-center gap-1">
                  <MapPin className="size-3.5" aria-hidden />
                  {job.location || 'Location not stated'}
                </span>
                {job.role && <span className="font-medium text-ink">{job.role}</span>}
              </p>
            </div>
            {job.fit_band && <FitBadge band={job.fit_band} score={job.score ?? undefined} />}
          </div>

          {job.matched_skills.length + job.missing_skills.length > 0 && (
            <div className="mt-3 space-y-2">
              <p className="flex items-center gap-3 text-sm">
                <span className="inline-flex items-center gap-1 font-medium text-fit-strong">
                  <Check className="size-4" aria-hidden />
                  {plural(job.matched_skills.length, 'skill')}
                </span>
                <span aria-hidden className="text-muted">·</span>
                <span className="inline-flex items-center gap-1 font-medium text-fit-weak">
                  <X className="size-4" aria-hidden />
                  {job.missing_skills.length} missing
                </span>
              </p>
              <SkillList skills={job.matched_skills} kind="matched" max={8} />
              {job.missing_skills.length > 0 && <SkillList skills={job.missing_skills} kind="missing" max={5} />}
            </div>
          )}

          <div className="mt-4 print:hidden">
            <Textarea
              label="Note"
              hint="(only in this browser)"
              rows={2}
              value={job.note ?? ''}
              placeholder="e.g. Referral from Sam, apply by Friday"
              onChange={(e) => onNote(e.target.value)}
              className="resize-y"
            />
          </div>
          {job.note && (
            <p className="mt-3 hidden text-sm print:block">
              <span className="font-semibold">Note: </span>
              {job.note}
            </p>
          )}

          <div className="mt-3 flex items-center justify-between gap-3 text-xs text-muted">
            <span>Saved {Number.isNaN(savedOn.getTime()) ? '' : savedOn.toLocaleDateString()}</span>
            <Button variant="ghost" size="sm" onClick={onRemove} className="print:hidden" aria-label={`Remove ${name}`}>
              <Trash2 className="size-4" aria-hidden />
              Remove
            </Button>
          </div>
        </div>
      </div>
    </article>
  )
}

export default function ShortlistPage() {
  const { items, remove, setNote } = useShortlist()
  const [selected, setSelected] = useState<string[]>([])
  const [today] = useState(() => new Date().toLocaleDateString())
  const navigate = useNavigate()
  const toast = useToast()
  const chosen = selected.filter((id) => items.some((j) => j.job_id === id))

  const toggleSelect = (id: string) =>
    setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : s.length >= MAX_COMPARE ? s : [...s, id]))

  const exportCsv = () => {
    const date = new Date().toISOString().slice(0, 10)
    downloadCsv(`nokri-shortlist-${date}.csv`, shortlistToCsv(items))
    toast(`Exported ${plural(items.length, 'job')} to CSV`, 'success')
  }

  if (!items.length) {
    return (
      <div className={PRINT_ROOT}>
        <PageHeader title="Shortlist" />
        <EmptyState
          icon={<Bookmark className="size-8" aria-hidden />}
          title="No saved jobs yet"
          action={
            <Link to="/jobs" className={linkButton()}>
              Find jobs
            </Link>
          }
        >
          Press Save on any job to keep it here. Your shortlist stays in this browser only.
        </EmptyState>
      </div>
    )
  }

  return (
    <div className={PRINT_ROOT}>
      <div className="mb-4 hidden border-b border-line pb-3 print:block">
        <p className="text-lg font-semibold">Nokri</p>
        <p className="text-sm text-muted">
          {plural(items.length, 'saved job')} · printed {today}
        </p>
      </div>
      <PageHeader
        title="Shortlist"
        subtitle={<span className="print:hidden">{plural(items.length, 'saved job')} · kept only in this browser</span>}
        actions={
          <div className="flex flex-wrap gap-2 print:hidden">
            <Button variant="secondary" onClick={exportCsv}>
              <FileDown className="size-4" aria-hidden />
              Export CSV
            </Button>
            <Button variant="secondary" onClick={() => window.print()}>
              <Printer className="size-4" aria-hidden />
              Export PDF
            </Button>
          </div>
        }
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-surface-2 px-4 py-2.5 print:hidden">
        <p className="text-sm text-muted" aria-live="polite">
          {chosen.length === 0 ? `Select 2 or ${MAX_COMPARE} jobs to compare them side by side.` : `${chosen.length} of ${MAX_COMPARE} selected`}
        </p>
        <div className="flex gap-2">
          {chosen.length > 0 && (
            <Button variant="ghost" size="sm" onClick={() => setSelected([])}>
              Clear
            </Button>
          )}
          <Button size="sm" disabled={chosen.length < 2} onClick={() => navigate(`/compare?ids=${encodeURIComponent(chosen.join(','))}`)}>
            <Columns3 className="size-4" aria-hidden />
            Compare selected{chosen.length ? ` (${chosen.length})` : ''}
          </Button>
        </div>
      </div>

      <ul className="space-y-3 print:space-y-0">
        {items.map((job) => (
          <li key={job.job_id}>
            <SavedJobItem
              job={job}
              selected={chosen.includes(job.job_id)}
              selectDisabled={!chosen.includes(job.job_id) && chosen.length >= MAX_COMPARE}
              onSelect={() => toggleSelect(job.job_id)}
              onRemove={() => {
                remove(job.job_id)
                toast(`Removed ${job.title}`)
              }}
              onNote={(n) => setNote(job.job_id, n)}
            />
          </li>
        ))}
      </ul>
    </div>
  )
}
