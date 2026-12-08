import type { RankedJob } from '../../api/client'
import { bandFromScore, bandRank } from '../../lib/fit'
import type { SortKey } from './params'

export const RANK_PAGE_SIZE = 10

const byText = (a?: string | null, b?: string | null) => (a ?? '').localeCompare(b ?? '', undefined, { sensitivity: 'base' })

export function sortJobs(jobs: RankedJob[], sort: SortKey): RankedJob[] {
  if (sort === 'title') return [...jobs].sort((a, b) => byText(a.title, b.title) || a.rank - b.rank)
  if (sort === 'company') return [...jobs].sort((a, b) => byText(a.company, b.company) || a.rank - b.rank)
  // Best fit: band first (calibrated), then the engine's rank.
  const band = (j: RankedJob) => bandRank(j.fit?.fit_band ?? bandFromScore(j.score))
  return [...jobs].sort((a, b) => band(b) - band(a) || a.rank - b.rank)
}
