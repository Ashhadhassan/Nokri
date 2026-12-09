import type { FitBand } from '../api/client'

export const FIT_BANDS: FitBand[] = ['strong', 'good', 'partial', 'weak']

export const FIT_LABEL: Record<FitBand, string> = {
  strong: 'Strong fit',
  good: 'Good fit',
  partial: 'Partial fit',
  weak: 'Weak fit',
}

/** Tailwind classes per band, built only from design tokens. */
export const FIT_CLASS: Record<FitBand, { text: string; bg: string; bar: string }> = {
  strong: { text: 'text-fit-strong', bg: 'bg-fit-strong-soft', bar: 'bg-fit-strong' },
  good: { text: 'text-fit-good', bg: 'bg-fit-good-soft', bar: 'bg-fit-good' },
  partial: { text: 'text-fit-partial', bg: 'bg-fit-partial-soft', bar: 'bg-fit-partial' },
  weak: { text: 'text-fit-weak', bg: 'bg-fit-weak-soft', bar: 'bg-fit-weak' },
}

/** Fallback when an older API returns no `fit`: bands from the raw 0-100 score. */
export function bandFromScore(score: number): FitBand {
  if (score >= 70) return 'strong'
  if (score >= 50) return 'good'
  if (score >= 30) return 'partial'
  return 'weak'
}

export function bandRank(b: FitBand): number {
  return FIT_BANDS.length - FIT_BANDS.indexOf(b)
}

export const COMPONENT_LABEL: Record<string, string> = {
  skill_coverage: 'Skills covered',
  text_similarity: 'Overall similarity',
  experience_fit: 'Experience',
  title_similarity: 'Job title',
}
