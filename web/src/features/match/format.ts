export const num = (n: number) => (n % 1 === 0 ? String(n) : n.toFixed(1))

/** "5–15 yrs", "3+ yrs", "up to 8 yrs", or null when the job states no requirement. */
export function requiredRange(min?: number | null, max?: number | null): string | null {
  if (min != null && max != null) return min === max ? `${num(min)} yrs` : `${num(min)}–${num(max)} yrs`
  if (min != null) return `${num(min)}+ yrs`
  if (max != null) return `up to ${num(max)} yrs`
  return null
}

export function ordinal(n: number): string {
  const r = Math.round(n)
  const s = r % 100 >= 11 && r % 100 <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[r % 10] ?? 'th'
  return `${r}${s}`
}
