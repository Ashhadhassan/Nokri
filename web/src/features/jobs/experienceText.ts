import { years } from '../../lib/format'
import type { ExperienceFit } from './types'

export function requiredRange(e?: ExperienceFit | null, raw?: string | null): string | null {
  const min = e?.required_min
  const max = e?.required_max
  if (min != null && max != null) return `${min}–${max} yrs`
  if (min != null) return `${min}+ yrs`
  if (max != null) return `up to ${max} yrs`
  return raw?.trim() || null
}

/** One-line experience hint ("Meets 3–10 yrs", "Wants 5+ yrs, you have 3"). Icon + text, never colour alone. */
export function experienceHint(e?: ExperienceFit | null, raw?: string | null): { text: string; tone: 'ok' | 'warn' | 'info' } | null {
  const range = requiredRange(e, raw)
  switch (e?.status) {
    case 'meets':
      return { text: range ? `Meets ${range}` : 'Meets experience', tone: 'ok' }
    case 'below':
      return { text: `Wants ${range ?? 'more experience'}${e.candidate_years != null ? `, you have ${years(e.candidate_years)}` : ''}`, tone: 'warn' }
    case 'above':
      return { text: `You exceed ${range ?? 'the range'}`, tone: 'info' }
    default:
      return range ? { text: `Experience: ${range}`, tone: 'info' } : null
  }
}

/** "3 to 10 Years" → {min: 3, max: 10}; "5+ years" → {min: 5}. */
export function parseExperience(raw?: string | null): { min?: number; max?: number } {
  if (!raw) return {}
  const range = raw.match(/(\d+(?:\.\d+)?)\s*(?:to|-|–)\s*(\d+(?:\.\d+)?)/i)
  if (range) return { min: Number(range[1]), max: Number(range[2]) }
  const single = raw.match(/(\d+(?:\.\d+)?)/)
  return single ? { min: Number(single[1]) } : {}
}

export function experienceFit(raw: string | null | undefined, mine: number | null | undefined, known?: ExperienceFit | null): ExperienceFit | null {
  if (known && known.status !== 'unknown') return known
  const { min, max } = parseExperience(raw)
  if (min == null && max == null) return null
  const status: ExperienceFit['status'] =
    mine == null ? 'unknown' : min != null && mine < min ? 'below' : max != null && mine > max ? 'above' : 'meets'
  return { required_min: min ?? null, required_max: max ?? null, candidate_years: mine ?? null, status }
}
