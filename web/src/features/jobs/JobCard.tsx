import { useId } from 'react'
import { Link } from 'react-router'
import { ArrowRight, Bookmark, BookmarkCheck, Building2, Check, Copy, MapPin, ThumbsDown, ThumbsUp, X } from 'lucide-react'
import type { JobSummary, RankedJob } from '../../api/client'
import { Card, FitBadge, SkillList } from '../../components/ui'
import { bandFromScore } from '../../lib/fit'
import { cn } from '../../lib/cn'
import { plural } from '../../lib/format'
import { snapshotOf, useShortlist } from '../shortlist/store'
import { ExperienceHint } from './experience'
import { COMPARE_MAX, useCompareSelection, useFeedback, type Vote } from './hooks'

const isRanked = (j: RankedJob | JobSummary): j is RankedJob => 'score' in j

export function SaveButton({ saved, onToggle, className }: { saved: boolean; onToggle: () => void; className?: string }) {
  const Icon = saved ? BookmarkCheck : Bookmark
  return (
    <button
      type="button"
      aria-pressed={saved}
      onClick={onToggle}
      className={cn(
        'inline-flex h-8 items-center gap-1.5 rounded-lg border px-3 text-sm font-medium transition',
        saved ? 'border-brand/40 bg-brand-soft text-brand' : 'border-line bg-surface text-ink hover:bg-surface-2',
        className,
      )}
    >
      <Icon className="size-4" aria-hidden />
      {saved ? 'Saved' : 'Save'}
    </button>
  )
}

function FeedbackButtons({ jobId, engine, title }: { jobId: string; engine?: string; title: string }) {
  const { vote, choose } = useFeedback(jobId, engine)
  const btn = (v: Vote, label: string, Icon: typeof ThumbsUp) => (
    <button
      type="button"
      aria-pressed={vote === v}
      aria-label={label}
      title={vote === v ? `${label} (click again to undo)` : label}
      onClick={() => choose(v)}
      className={cn(
        'inline-flex size-8 items-center justify-center rounded-lg transition',
        vote === v ? (v === 'up' ? 'bg-fit-strong-soft text-fit-strong' : 'bg-fit-weak-soft text-fit-weak') : 'text-muted hover:bg-surface-2 hover:text-ink',
      )}
    >
      <Icon className="size-4" aria-hidden fill={vote === v ? 'currentColor' : 'none'} fillOpacity={0.25} />
    </button>
  )
  return (
    <div role="group" aria-label={`Was ${title} a good match?`} className="flex items-center">
      {btn('up', 'Good match', ThumbsUp)}
      {btn('down', 'Poor match', ThumbsDown)}
    </div>
  )
}

export function JobCard({ job, engine, linkState }: { job: RankedJob | JobSummary; engine?: string; linkState?: unknown }) {
  const titleId = useId()
  const shortlist = useShortlist()
  const compare = useCompareSelection()
  const ranked = isRanked(job) ? job : null
  const skills = isRanked(job) ? [] : (job.skills ?? [])
  const band = ranked ? (ranked.fit?.fit_band ?? bandFromScore(ranked.score)) : null
  const matched = ranked?.matched_skills ?? []
  const missing = ranked?.missing_skills ?? []
  const saved = shortlist.has(job.job_id)
  const inCompare = compare.has(job.job_id)
  const compareDisabled = !inCompare && compare.full

  return (
    <article
      aria-labelledby={titleId}
      className="rounded-[var(--radius-card)] border border-line bg-surface p-4 shadow-[var(--shadow-card)] transition hover:border-brand/40 sm:p-5"
    >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 id={titleId} className="text-base font-semibold leading-snug sm:text-lg">
              {job.title}
            </h3>
            <p className="mt-1 flex flex-col gap-0.5 text-sm text-muted sm:flex-row sm:flex-wrap sm:items-center sm:gap-x-1.5">
              <span className="inline-flex items-center gap-1">
                <Building2 className="size-3.5" aria-hidden />
                {job.company || 'Unknown company'}
              </span>
              <span aria-hidden className="hidden sm:inline">
                ·
              </span>
              <span className="inline-flex items-center gap-1">
                <MapPin className="size-3.5" aria-hidden />
                {job.location || 'Location not stated'}
              </span>
            </p>
            <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
              {job.role && <span className="font-medium">{job.role}</span>}
              <ExperienceHint fit={ranked?.fit?.experience} raw={job.experience} />
            </p>
          </div>
          {band && ranked && <FitBadge band={band} score={ranked.score} />}
        </div>

        {ranked ? (
          <div className="mt-4 space-y-2">
            <p className="flex items-center gap-3 text-sm">
              <span className="inline-flex items-center gap-1 font-medium text-fit-strong">
                <Check className="size-4" aria-hidden />
                {plural(matched.length, 'skill')}
              </span>
              <span aria-hidden className="text-muted">·</span>
              <span className={cn('inline-flex items-center gap-1 font-medium', missing.length ? 'text-fit-weak' : 'text-muted')}>
                <X className="size-4" aria-hidden />
                {missing.length} missing
              </span>
            </p>
            {matched.length > 0 && <SkillList skills={matched} kind="matched" max={6} />}
          </div>
        ) : (
          skills.length > 0 && (
            <div className="mt-4">
              <SkillList skills={skills} max={6} />
            </div>
          )
        )}

        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-line pt-3">
          <SaveButton saved={saved} onToggle={() => shortlist.toggle(snapshotOf(job))} />
          <label
            className={cn('inline-flex select-none items-center gap-2 text-sm', compareDisabled ? 'cursor-not-allowed text-muted' : 'cursor-pointer')}
            title={compareDisabled ? `You can compare up to ${COMPARE_MAX} jobs` : undefined}
          >
            <input
              type="checkbox"
              checked={inCompare}
              disabled={compareDisabled}
              onChange={() => compare.toggle(snapshotOf(job))}
              className="size-4 accent-[var(--brand)]"
            />
            Compare
          </label>
          {ranked && <FeedbackButtons jobId={job.job_id} engine={engine} title={job.title} />}
          {job.posting_count > 1 && (
            <span
              className="order-last inline-flex w-full items-center gap-1 text-xs text-muted sm:order-none sm:ml-auto sm:w-auto"
              title="Postings with exactly this job text"
            >
              <Copy className="size-3.5" aria-hidden />+{(job.posting_count - 1).toLocaleString()} similar postings
            </span>
          )}
          <Link
            to={`/jobs/${encodeURIComponent(job.job_id)}`}
            state={linkState}
            aria-describedby={titleId}
            className={cn(
              'ml-auto inline-flex items-center gap-1 rounded-lg text-sm font-semibold text-brand hover:underline',
              job.posting_count > 1 && 'sm:ml-0',
            )}
          >
            View details
            <ArrowRight className="size-4" aria-hidden />
          </Link>
        </div>
    </article>
  )
}

export function JobCardSkeleton() {
  return (
    <Card className="space-y-3 p-5" aria-hidden>
      <div className="flex justify-between gap-4">
        <div className="flex-1 space-y-2">
          <div className="h-5 w-2/3 animate-pulse rounded-md bg-surface-2" />
          <div className="h-4 w-1/2 animate-pulse rounded-md bg-surface-2" />
        </div>
        <div className="h-7 w-24 animate-pulse rounded-full bg-surface-2" />
      </div>
      <div className="flex gap-2">
        {[16, 20, 14, 18].map((w) => (
          <div key={w} className="h-6 animate-pulse rounded-full bg-surface-2" style={{ width: `${w * 4}px` }} />
        ))}
      </div>
      <div className="h-8 w-full animate-pulse rounded-md bg-surface-2" />
    </Card>
  )
}
