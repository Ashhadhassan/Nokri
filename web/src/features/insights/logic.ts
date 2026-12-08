/** Pure helpers for the Insights page (no React), so the maths is easy to test. */
import type { FitBand, RankedJob, SkillGap } from '../../api/client'
import { bandFromScore, FIT_BANDS } from '../../lib/fit'

export const MAX_WHAT_IF = 5

const lc = (s: string) => s.trim().toLowerCase()

/** Gaps the user doesn't already have, ranked by jobs improved, then by how many jobs ask for it. */
export function visibleGaps(gaps: SkillGap[], skills: string[]): SkillGap[] {
  const have = new Set(skills.map(lc))
  return gaps
    .filter((g) => !have.has(lc(g.skill)))
    .sort((a, b) => b.unlocks - a.unlocks || b.job_count - a.job_count || a.skill.localeCompare(b.skill))
}

/** "A", "A and B", "A, B and C". */
export function joinWords(words: string[]): string {
  if (words.length <= 1) return words.join('')
  return `${words.slice(0, -1).join(', ')} and ${words[words.length - 1]}`
}

export interface Headline {
  skills: string[]
  /** Upper bound on jobs improved: the sum of unlocks, capped at the jobs analysed (jobs can overlap). */
  upTo: number
  analyzed: number
}

/**
 * The roadmap headline. Unlock counts of different skills can refer to the same job,
 * so their sum is only an upper bound; we say "up to" and never exceed the jobs analysed.
 */
export function buildHeadline(gaps: SkillGap[], analyzed: number, take = 3): Headline | null {
  const top = gaps.filter((g) => g.unlocks > 0).slice(0, take)
  if (!top.length || analyzed <= 0) return null
  const sum = top.reduce((n, g) => n + g.unlocks, 0)
  return { skills: top.map((g) => g.skill), upTo: Math.min(sum, analyzed), analyzed }
}

export function headlineText(h: Headline): string {
  return `Learning ${joinWords(h.skills)} would improve your fit for up to ${h.upTo} of your top ${h.analyzed} jobs`
}

export const bandOf = (job: RankedJob): FitBand => job.fit?.fit_band ?? bandFromScore(job.score)

export type BandCounts = Record<FitBand, number>

export function bandCounts(jobs: RankedJob[]): BandCounts {
  const out: BandCounts = { strong: 0, good: 0, partial: 0, weak: 0 }
  for (const j of jobs) out[bandOf(j)] += 1
  return out
}

export function bandDeltas(before: BandCounts, after: BandCounts): BandCounts {
  return Object.fromEntries(FIT_BANDS.map((b) => [b, after[b] - before[b]])) as BandCounts
}

/** "+3", "-2", "±0". */
export const signed = (n: number) => (n > 0 ? `+${n}` : n < 0 ? `−${Math.abs(n)}` : '±0')

export interface JobChange {
  job: RankedJob
  beforeRank: number
  afterRank: number | null
  before: FitBand
  after: FitBand | null
  /** Positive when the band got better. */
  direction: number
}

/** Follow each of the user's current top jobs into the what-if results. */
export function jobChanges(before: RankedJob[], after: RankedJob[] | undefined, limit = 10): JobChange[] {
  const byId = new Map((after ?? []).map((j) => [j.job_id, j]))
  return before.slice(0, limit).map((job) => {
    const next = after ? byId.get(job.job_id) : undefined
    const b = bandOf(job)
    const a = next ? bandOf(next) : null
    return {
      job,
      beforeRank: job.rank,
      afterRank: next ? next.rank : null,
      before: b,
      after: a,
      direction: a ? FIT_BANDS.indexOf(b) - FIT_BANDS.indexOf(a) : 0,
    }
  })
}

/** Short stable hash so query keys don't carry the whole resume text. */
export function hashText(s: string): string {
  let h = 5381
  for (let i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) | 0
  return (h >>> 0).toString(36)
}
