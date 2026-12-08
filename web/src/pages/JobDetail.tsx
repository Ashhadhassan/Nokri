import { useMemo } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import { ArrowLeft, Briefcase, Building2, Clock, Copy, FileText, MapPin, SearchX } from 'lucide-react'
import { ApiError, errorMessage, type MatchResult, type RankedJob } from '../api/client'
import { Badge, Card, EmptyState, ErrorBox, FitBadge, ScoreBreakdown, Skeleton, SkillChip, SkillList } from '../components/ui'
import { ExperienceHint } from '../features/jobs/experience'
import { experienceHint, requiredRange } from '../features/jobs/experienceText'
import { HighlightedDescription, HighlightLegend, type SpanKind } from '../features/jobs/HighlightedDescription'
import { useJobDetail, useJobFit } from '../features/jobs/hooks'
import { SaveButton } from '../features/jobs/JobCard'
import { linkButton } from '../features/jobs/linkButton'
import { lastJobsUrl } from '../features/jobs/params'
import { snapshotOf, useShortlist } from '../features/shortlist/store'
import { bandFromScore } from '../lib/fit'
import { years } from '../lib/format'
import { useProfile } from '../state/profile'

function BackLink() {
  const loc = useLocation()
  const from = (loc.state as { from?: string } | null)?.from
  const to = from && from.startsWith('/jobs') ? from : lastJobsUrl()
  return (
    <Link to={to} className="mb-4 inline-flex items-center gap-1.5 text-sm font-medium text-muted hover:text-ink">
      <ArrowLeft className="size-4" aria-hidden />
      Back to results
    </Link>
  )
}

function FitPanel({ fit, loading, error, onRetry }: { fit?: RankedJob | MatchResult; loading: boolean; error: unknown; onRetry: () => void }) {
  const { profile } = useProfile()
  if (loading) {
    return (
      <div className="space-y-3" aria-busy="true" aria-label="Loading your fit">
        <Skeleton className="h-8 w-32" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-16 w-full" />
      </div>
    )
  }
  if (error) return <ErrorBox onRetry={onRetry}>{errorMessage(error)}</ErrorBox>
  if (!fit) return null
  const band = fit.fit?.fit_band ?? bandFromScore(fit.score)
  const exp = fit.fit?.experience
  const hint = experienceHint(exp)
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <FitBadge band={band} score={fit.score} />
        {fit.fit?.percentile != null && <span className="text-sm text-muted">Better than {Math.round(fit.fit.percentile)}% of matches</span>}
      </div>
      {fit.explanation && <p className="text-sm leading-relaxed text-muted">{fit.explanation}</p>}
      {fit.fit?.components && (
        <section aria-labelledby="why-score">
          <h3 id="why-score" className="mb-3 text-sm font-semibold">
            Why this score
          </h3>
          <ScoreBreakdown components={fit.fit.components} />
        </section>
      )}
      <section aria-labelledby="exp-fit">
        <h3 id="exp-fit" className="mb-1.5 text-sm font-semibold">
          Experience
        </h3>
        <p className="text-sm">
          Job asks for {requiredRange(exp) ?? 'unspecified experience'} · you have {years(exp?.candidate_years ?? profile?.experienceYears)}
        </p>
        {hint && exp?.status !== 'unknown' && <ExperienceHint fit={exp} className="mt-1" />}
      </section>
      <section aria-labelledby="have-skills">
        <h3 id="have-skills" className="mb-2 text-sm font-semibold">
          Skills you have ({fit.matched_skills?.length ?? 0})
        </h3>
        <SkillList skills={fit.matched_skills ?? []} kind="matched" empty="None of this job's skills were found in your resume." />
      </section>
      <section aria-labelledby="missing-skills">
        <h3 id="missing-skills" className="mb-2 text-sm font-semibold">
          Skills to build ({fit.missing_skills?.length ?? 0})
        </h3>
        <SkillList skills={fit.missing_skills ?? []} kind="missing" empty="You cover every skill this job lists." />
      </section>
    </div>
  )
}

export default function JobDetailPage() {
  const { jobId } = useParams()
  const { profile, hasProfile } = useProfile()
  const detail = useJobDetail(jobId)
  const fit = useJobFit(detail.data)
  const shortlist = useShortlist()

  const kindOf = useMemo(() => {
    const lc = (s: string) => s.toLowerCase()
    const matched = new Set((fit.data?.matched_skills ?? (fit.data ? [] : (profile?.skills ?? []))).map(lc))
    const missing = new Set((fit.data?.missing_skills ?? []).map(lc))
    return (skill: string): SpanKind => {
      if (!hasProfile) return 'neutral'
      if (matched.has(lc(skill))) return 'matched'
      if (missing.has(lc(skill))) return 'missing'
      return 'neutral'
    }
  }, [fit.data, profile, hasProfile])

  if (detail.isLoading) {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Loading job">
        <Skeleton className="h-5 w-32" />
        <Skeleton className="h-9 w-2/3" />
        <Skeleton className="h-5 w-1/2" />
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
          <Skeleton className="h-72 w-full" />
          <Skeleton className="h-72 w-full" />
        </div>
      </div>
    )
  }

  if (detail.error instanceof ApiError && detail.error.status === 404) {
    return (
      <>
        <BackLink />
        <EmptyState
          icon={<SearchX className="size-8" aria-hidden />}
          title="We couldn't find that job"
          action={
            <Link to="/jobs" className={linkButton('secondary')}>
              Browse all jobs
            </Link>
          }
        >
          It may have been removed from the index, or the link is incomplete.
        </EmptyState>
      </>
    )
  }

  if (detail.isError || !detail.data) {
    return (
      <>
        <BackLink />
        <ErrorBox onRetry={() => void detail.refetch()}>{errorMessage(detail.error)}</ErrorBox>
      </>
    )
  }

  const job = detail.data
  const saved = shortlist.has(job.job_id)
  const toggleSave = () =>
    shortlist.toggle(
      snapshotOf(
        job,
        fit.data
          ? { score: fit.data.score, fit_band: fit.data.fit?.fit_band, matched_skills: fit.data.matched_skills, missing_skills: fit.data.missing_skills }
          : null,
      ),
    )

  return (
    <article aria-labelledby="job-title">
      <BackLink />
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 id="job-title" className="text-2xl font-semibold tracking-tight sm:text-3xl">
            {job.title}
          </h1>
          <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-muted">
            <span className="inline-flex items-center gap-1.5">
              <Building2 className="size-4" aria-hidden />
              {job.company || 'Unknown company'}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <MapPin className="size-4" aria-hidden />
              {job.location || 'Location not stated'}
            </span>
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {job.role && (
              <Badge>
                <Briefcase className="size-3.5" aria-hidden />
                {job.role}
              </Badge>
            )}
            {job.experience && (
              <Badge>
                <Clock className="size-3.5" aria-hidden />
                {job.experience}
              </Badge>
            )}
            {job.posting_count > 1 && (
              <Badge title="Postings with exactly this job text">
                <Copy className="size-3.5" aria-hidden />+{(job.posting_count - 1).toLocaleString()} similar postings
              </Badge>
            )}
          </div>
        </div>
        <SaveButton saved={saved} onToggle={toggleSave} className="h-10 px-4" />
      </header>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px] lg:items-start">
        <Card className="p-5 sm:p-6">
          <h2 className="mb-3 text-lg font-semibold">Job description</h2>
          <HighlightedDescription text={job.description} spans={job.skill_spans ?? []} kindOf={kindOf} />
          {(job.skill_spans?.length ?? 0) > 0 && (
            <div className="mt-5 border-t border-line pt-4">
              <HighlightLegend personal={hasProfile} />
            </div>
          )}
          {(job.skills?.length ?? 0) > 0 && (
            <section aria-labelledby="job-skills" className="mt-6">
              <h3 id="job-skills" className="mb-2 text-sm font-semibold">
                Skills this job lists
              </h3>
              <div className="flex flex-wrap gap-1.5">
                {(job.skills ?? []).map((s) => (
                  <SkillChip key={s} skill={s} kind={kindOf(s)} />
                ))}
              </div>
            </section>
          )}
        </Card>

        <Card className="p-5 sm:p-6 lg:sticky lg:top-20">
          <h2 className="mb-4 text-lg font-semibold">Your fit</h2>
          {hasProfile ? (
            <FitPanel fit={fit.data} loading={fit.isLoading} error={fit.error} onRetry={() => void fit.refetch()} />
          ) : (
            <div className="space-y-3 text-sm text-muted">
              <p>Add your resume to see how well you match this job, which skills you already have and what to build next.</p>
              <Link to="/" className={linkButton()}>
                <FileText className="size-4" aria-hidden />
                Add your resume
              </Link>
            </div>
          )}
        </Card>
      </div>
    </article>
  )
}
