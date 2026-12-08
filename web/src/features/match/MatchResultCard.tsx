import { Loader2, Sparkles } from 'lucide-react'
import type { MatchResult } from '../../api/client'
import { Card, FitBadge, ScoreBreakdown, SkillChip, SkillList } from '../../components/ui'
import { cn } from '../../lib/cn'
import { bandFromScore } from '../../lib/fit'
import { ExperienceLine } from './ExperienceLine'
import { ordinal } from './format'

function Section({ title, children, aside }: { title: string; children: React.ReactNode; aside?: React.ReactNode }) {
  return (
    <section className="border-t border-line px-5 py-4">
      <div className="mb-3 flex items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold">{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  )
}

/** Fit band, explanation, score breakdown and skills for one job. Dims (not unmounts) while re-running. */
export function MatchResultCard({
  result,
  jobTitle,
  updating,
  onAddSkill,
}: {
  result: MatchResult
  jobTitle: string
  updating?: boolean
  onAddSkill: (skill: string) => void
}) {
  const fit = result.fit ?? null
  const band = fit?.fit_band ?? bandFromScore(result.score)
  const matched = result.matched_skills ?? []
  const missing = result.missing_skills ?? []

  return (
    <Card aria-busy={updating || undefined}>
      <div className={cn('transition-opacity', updating && 'opacity-70')}>
        <div className="flex flex-wrap items-start justify-between gap-3 px-5 py-4">
          <div className="min-w-0">
            <p className="text-xs font-medium uppercase tracking-wider text-muted">Your fit for</p>
            <h2 className="mt-0.5 truncate text-lg font-semibold">{result.title || jobTitle || 'This job'}</h2>
            {result.company && <p className="text-sm text-muted">{result.company}</p>}
          </div>
          <div className="flex flex-col items-end gap-1">
            <FitBadge band={band} score={result.score} />
            {updating ? (
              <span role="status" className="flex items-center gap-1 text-xs font-medium text-muted">
                <Loader2 className="size-3 animate-spin" aria-hidden />
                Updating…
              </span>
            ) : (
              fit && <span className="text-xs text-muted">{ordinal(fit.percentile)} percentile</span>
            )}
          </div>
        </div>

        <p className="px-5 pb-4 text-sm leading-relaxed text-pretty">{result.explanation}</p>

        {fit?.experience && (
          <div className="border-t border-line px-5 py-3">
            <ExperienceLine experience={fit.experience} />
          </div>
        )}

        <Section title="Why this score">
          {fit ? (
            <ScoreBreakdown components={fit.components} />
          ) : (
            <p className="text-sm text-muted">
              This server does not provide a score breakdown. Raw score: <span className="font-mono">{result.score.toFixed(1)}</span> / 100.
            </p>
          )}
        </Section>

        <Section title="Skills you have" aside={<span className="text-xs text-muted tabular-nums">{matched.length}</span>}>
          <SkillList skills={matched} kind="matched" empty="None of this job's skills were found in your profile." />
        </Section>

        <Section title="Skills to add or learn" aside={<span className="text-xs text-muted tabular-nums">{missing.length}</span>}>
          {missing.length ? (
            <>
              <ul className="flex flex-wrap gap-1.5" aria-label="Missing skills">
                {missing.map((s) => (
                  <li key={s}>
                    <SkillChip skill={s} kind="missing" onAdd={() => !updating && onAddSkill(s)} />
                  </li>
                ))}
              </ul>
              <p className="mt-3 flex items-start gap-1.5 text-xs text-muted">
                <Sparkles className="mt-px size-3.5 shrink-0 text-brand" aria-hidden />
                Already have one of these? Press + to add it to your profile and see how your fit changes.
              </p>
            </>
          ) : (
            <p className="text-sm text-muted">You have every skill this job lists.</p>
          )}
        </Section>
      </div>
    </Card>
  )
}
