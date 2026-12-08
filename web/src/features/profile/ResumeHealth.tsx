import { AlertTriangle, CircleCheck, CircleX } from 'lucide-react'
import type { ReviewResponse } from '../../api/client'
import { errorMessage } from '../../api/client'
import { Card, CardHeader, ErrorBox, Skeleton } from '../../components/ui'
import { cn } from '../../lib/cn'
import { useReview } from './api'

type Status = ReviewResponse['checks'][number]['status']

const STATUS: Record<Status, { icon: typeof CircleCheck; label: string; text: string; bg: string }> = {
  pass: { icon: CircleCheck, label: 'Pass', text: 'text-fit-strong', bg: 'bg-fit-strong-soft' },
  warn: { icon: AlertTriangle, label: 'Could improve', text: 'text-fit-partial', bg: 'bg-fit-partial-soft' },
  fail: { icon: CircleX, label: 'Fix this', text: 'text-fit-weak', bg: 'bg-fit-weak-soft' },
}

function grade(score: number) {
  if (score >= 80) return { label: 'Great', stroke: 'stroke-fit-strong', text: 'text-fit-strong' }
  if (score >= 60) return { label: 'Good', stroke: 'stroke-fit-good', text: 'text-fit-good' }
  if (score >= 40) return { label: 'Needs work', stroke: 'stroke-fit-partial', text: 'text-fit-partial' }
  return { label: 'Weak', stroke: 'stroke-fit-weak', text: 'text-fit-weak' }
}

/** Circular 0-100 meter. The number and grade are text, so colour is never the only cue. */
function ScoreRing({ score }: { score: number }) {
  const s = Math.max(0, Math.min(100, Math.round(score)))
  const g = grade(s)
  const r = 34
  const c = 2 * Math.PI * r
  return (
    <div className="flex items-center gap-4">
      <div
        className="relative size-24 shrink-0"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={s}
        aria-label="Resume health score"
        aria-valuetext={`${s} out of 100, ${g.label}`}
      >
        <svg viewBox="0 0 80 80" className="size-full -rotate-90" aria-hidden>
          <circle cx="40" cy="40" r={r} fill="none" strokeWidth="8" className="stroke-surface-2" />
          <circle
            cx="40"
            cy="40"
            r={r}
            fill="none"
            strokeWidth="8"
            strokeLinecap="round"
            strokeDasharray={c}
            strokeDashoffset={c * (1 - s / 100)}
            className={cn(g.stroke, 'transition-[stroke-dashoffset] duration-700')}
          />
        </svg>
        <span className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="font-mono text-2xl font-semibold tabular-nums leading-none">{s}</span>
          <span className="mt-0.5 text-[10px] text-muted">/ 100</span>
        </span>
      </div>
      <div>
        <p className={cn('text-lg font-semibold', g.text)}>{g.label}</p>
        <p className="text-sm text-muted">Checks for structure, impact and readability.</p>
      </div>
    </div>
  )
}

export function ResumeHealth({ resumeText }: { resumeText: string }) {
  const q = useReview(resumeText)
  const counts = q.data?.checks.reduce<Record<Status, number>>(
    (acc, c) => ({ ...acc, [c.status]: acc[c.status] + 1 }),
    { pass: 0, warn: 0, fail: 0 },
  )

  return (
    <Card aria-busy={q.isPending || undefined}>
      <CardHeader
        title="Resume health check"
        subtitle={counts ? `${counts.pass} passed · ${counts.warn + counts.fail} to improve` : 'Quick checks recruiters notice first'}
      />
      <div className="p-5">
        {q.isPending ? (
          <div className="space-y-4" aria-label="Checking your resume">
            <div className="flex items-center gap-4">
              <Skeleton className="size-24 rounded-full" />
              <div className="flex-1 space-y-2">
                <Skeleton className="h-5 w-24" />
                <Skeleton className="h-4 w-48" />
              </div>
            </div>
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-12 w-full" />
            ))}
          </div>
        ) : q.isError ? (
          <ErrorBox onRetry={() => void q.refetch()}>
            Could not run the health check. {errorMessage(q.error)}
          </ErrorBox>
        ) : (
          <div className="space-y-5">
            <ScoreRing score={q.data.score} />
            <ul className="space-y-2" aria-label="Checks">
              {q.data.checks.map((c) => {
                const st = STATUS[c.status]
                const Icon = st.icon
                return (
                  <li key={c.id} className="flex gap-3 rounded-lg border border-line p-3">
                    <span className={cn('flex size-7 shrink-0 items-center justify-center rounded-full', st.bg, st.text)}>
                      <Icon className="size-4" aria-hidden />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="flex flex-wrap items-center gap-x-2 text-sm font-medium">
                        {c.title}
                        <span className={cn('text-xs font-semibold', st.text)}>{st.label}</span>
                      </p>
                      <p className="mt-0.5 text-sm text-muted">{c.detail}</p>
                    </div>
                  </li>
                )
              })}
            </ul>
          </div>
        )}
      </div>
    </Card>
  )
}
