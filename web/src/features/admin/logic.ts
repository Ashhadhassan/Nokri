/** Pure helpers for the admin dashboard (formatting and benchmark table shaping). */
import type { AdminStats } from '../../api/client'

/** hits / (hits + misses), or null when the cache was never consulted. */
export function cacheHitRate(hits: number, misses: number): number | null {
  const total = hits + misses
  return total > 0 ? hits / total : null
}

/** 86400 → "1d 0h", 4500 → "1h 15m", 59 → "59s". */
export function humanizeUptime(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return '–'
  const s = Math.floor(seconds)
  const d = Math.floor(s / 86400)
  const h = Math.floor((s % 86400) / 3600)
  const m = Math.floor((s % 3600) / 60)
  if (d > 0) return `${d}d ${h}h`
  if (h > 0) return `${h}h ${m}m`
  if (m > 0) return `${m}m`
  return `${s}s`
}

export const BENCHMARK_LABEL: Record<string, string> = {
  hf_test: 'Human-labelled pairs (held-out jobs)',
  legacy_locked_100: 'Legacy 100-pair set (heuristic labels)',
}

const METRIC_BASE: Record<string, string> = { mrr: 'MRR', map: 'MAP' }

function baseLabel(key: string): string {
  if (METRIC_BASE[key]) return METRIC_BASE[key]
  const m = /^(ndcg|precision|recall|p|r)@(\d+)$/i.exec(key)
  if (m) return `${m[1].toLowerCase() === 'ndcg' ? 'NDCG' : m[1].toUpperCase()}@${m[2]}`
  return key.replace(/_/g, ' ')
}

/** Column heading for a metric key. */
export function metricLabel(key: string): string {
  if (key.endsWith('_minus_tfidf_job_ci')) return `${baseLabel(key.slice(0, -'_minus_tfidf_job_ci'.length))} vs tfidf (job-clustered CI)`
  if (key.endsWith('_minus_tfidf')) return `${baseLabel(key.slice(0, -'_minus_tfidf'.length))} vs tfidf`
  return baseLabel(key)
}

/** Three decimals with a typographic minus, so negative intervals stay readable. */
const f3 = (x: number) => (Number.isFinite(x) ? x.toFixed(3).replace(/^-/, '−') : '–')

/** [mean, lo, hi] → "0.721 [0.693–0.750]"; [lo, hi] → "[−0.075, 0.024]". */
export function formatMetric(v: unknown): string | null {
  if (!Array.isArray(v) || !v.every((x) => typeof x === 'number')) return null
  if (v.length === 3) {
    // Space the dash out when a bound is negative: "−0.075 [−0.132 – −0.018]".
    const dash = v[1] < 0 || v[2] < 0 ? ' – ' : '–'
    return `${f3(v[0])} [${f3(v[1])}${dash}${f3(v[2])}]`
  }
  if (v.length === 2) return `[${f3(v[0])}, ${f3(v[1])}]`
  if (v.length === 1) return f3(v[0])
  return null
}

/** The value used to pick the best engine: the mean of a [mean, lo, hi] list. Intervals don't compete. */
const pointOf = (v: unknown): number | null =>
  Array.isArray(v) && (v.length === 3 || v.length === 1) && typeof v[0] === 'number' ? v[0] : null

export interface BenchmarkTable {
  key: string
  label: string
  queries?: number
  engines: string[]
  metrics: { key: string; label: string }[]
  /** cells[engine][metric] = formatted text, or null when missing. */
  cells: Record<string, Record<string, string | null>>
  /** Engine with the highest mean for each metric (only for [mean, lo, hi] metrics). */
  best: Record<string, string | undefined>
}

type RawBenchmark = { queries?: unknown; results?: Record<string, Record<string, unknown>> }

export function benchmarkTables(stats: AdminStats | undefined): BenchmarkTable[] {
  const root = stats?.benchmarks as { benchmarks?: Record<string, RawBenchmark> } | null | undefined
  const all = root?.benchmarks
  if (!all || typeof all !== 'object') return []
  return Object.entries(all).flatMap(([key, b]) => {
    const results = b?.results
    if (!results || typeof results !== 'object') return []
    const engines = Object.keys(results)
    const metricKeys: string[] = []
    for (const e of engines)
      for (const [m, v] of Object.entries(results[e] ?? {})) if (Array.isArray(v) && !metricKeys.includes(m)) metricKeys.push(m)
    if (!metricKeys.length) return []

    const cells: BenchmarkTable['cells'] = {}
    for (const e of engines) cells[e] = Object.fromEntries(metricKeys.map((m) => [m, formatMetric(results[e]?.[m])]))

    const best: BenchmarkTable['best'] = {}
    for (const m of metricKeys) {
      let top: [string, number] | null = null
      for (const e of engines) {
        const p = pointOf(results[e]?.[m])
        if (p != null && (!top || p > top[1])) top = [e, p]
      }
      // Only highlight when there is something to compare against.
      const contenders = engines.filter((e) => pointOf(results[e]?.[m]) != null).length
      if (top && contenders > 1) best[m] = top[0]
    }

    return [
      {
        key,
        label: BENCHMARK_LABEL[key] ?? key.replace(/_/g, ' '),
        queries: typeof b.queries === 'number' ? b.queries : undefined,
        engines,
        metrics: metricKeys.map((m) => ({ key: m, label: metricLabel(m) })),
        cells,
        best,
      },
    ]
  })
}

export interface LatencyRow {
  engine: string
  p50: number | null
  p95: number | null
}

export function latencyRows(stats: AdminStats | undefined): LatencyRow[] {
  const root = stats?.benchmarks as { rank_latency?: Record<string, { p50_ms?: unknown; p95_ms?: unknown }> } | null | undefined
  const lat = root?.rank_latency
  if (!lat || typeof lat !== 'object') return []
  const num = (x: unknown) => (typeof x === 'number' && Number.isFinite(x) ? x : null)
  return Object.entries(lat).map(([engine, v]) => ({ engine, p50: num(v?.p50_ms), p95: num(v?.p95_ms) }))
}

export const formatMs = (ms: number | null) => (ms == null ? '–' : ms < 10 ? `${ms.toFixed(1)} ms` : `${Math.round(ms).toLocaleString()} ms`)

/** Smallest "nice" axis maximum (1, 2, 5 × 10^k steps, at most 5 ticks) that fits `max`. */
export function niceAxis(max: number): { top: number; step: number } {
  if (max <= 0) return { top: 1, step: 1 }
  const mag = 10 ** Math.floor(Math.log10(max))
  for (const m of [0.1, 0.2, 0.5, 1, 2, 5, 10]) {
    const step = Math.max(1, m * mag)
    if (max / step <= 5) return { top: Math.ceil(max / step) * step, step }
  }
  return { top: max, step: max }
}
