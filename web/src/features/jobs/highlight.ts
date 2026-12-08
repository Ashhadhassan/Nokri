import type { Schemas } from '../../api/client'

export type SkillSpan = Schemas['SkillSpan']

/** Split text into plain runs and skill spans. Overlapping or out-of-range spans are skipped. */
export function segment(text: string, spans: SkillSpan[]): { text: string; skill?: string }[] {
  const sorted = [...spans].filter((s) => s.start >= 0 && s.end <= text.length && s.end > s.start).sort((a, b) => a.start - b.start || b.end - a.end)
  const out: { text: string; skill?: string }[] = []
  let pos = 0
  for (const s of sorted) {
    if (s.start < pos) continue
    if (s.start > pos) out.push({ text: text.slice(pos, s.start) })
    out.push({ text: text.slice(s.start, s.end), skill: s.skill })
    pos = s.end
  }
  if (pos < text.length) out.push({ text: text.slice(pos) })
  return out
}
