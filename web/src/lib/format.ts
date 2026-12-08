export const pct = (x: number | null | undefined, digits = 0) =>
  x == null ? '–' : `${(x * 100).toFixed(digits)}%`

export const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`

export function years(n: number | null | undefined): string {
  if (n == null) return 'unknown'
  return `${n % 1 === 0 ? n : n.toFixed(1)} ${n === 1 ? 'year' : 'years'}`
}
