import { Fragment, type ReactNode } from 'react'
import { Check, X } from 'lucide-react'
import { segment, type SkillSpan } from './highlight'
import { cn } from '../../lib/cn'

export type SpanKind = 'matched' | 'missing' | 'neutral'

const MARK: Record<SpanKind, string> = {
  matched: 'bg-fit-strong-soft text-fit-strong underline decoration-solid decoration-2 underline-offset-4',
  missing: 'bg-fit-weak-soft text-fit-weak underline decoration-dashed decoration-2 underline-offset-4',
  neutral: 'bg-brand-soft text-ink underline decoration-dotted decoration-brand underline-offset-4',
}
const SR: Record<SpanKind, string> = { matched: ' (skill you have)', missing: ' (skill you are missing)', neutral: ' (skill)' }

/** Job description with recognised skills marked. State is shown by colour, underline style, icon and screen-reader text. */
export function HighlightedDescription({
  text,
  spans,
  kindOf,
}: {
  text: string
  spans: SkillSpan[]
  kindOf: (skill: string) => SpanKind
}) {
  const parts = segment(text, spans)
  return (
    <p className="whitespace-pre-line text-[15px] leading-7">
      {parts.map((p, i): ReactNode => {
        if (!p.skill) return <Fragment key={i}>{p.text}</Fragment>
        const kind = kindOf(p.skill)
        const Icon = kind === 'matched' ? Check : kind === 'missing' ? X : null
        return (
          <mark key={i} data-skill={p.skill} data-kind={kind} title={p.skill} className={cn('rounded px-0.5 font-medium', MARK[kind])}>
            {Icon && <Icon className="mr-0.5 inline size-3 -translate-y-px" aria-hidden />}
            {p.text}
            <span className="sr-only">{SR[kind]}</span>
          </mark>
        )
      })}
    </p>
  )
}

export function HighlightLegend({ personal }: { personal: boolean }) {
  const item = (kind: SpanKind, label: string) => (
    <span className="inline-flex items-center gap-1.5">
      <mark className={cn('rounded px-1 text-xs font-medium', MARK[kind])} aria-hidden>
        {kind === 'matched' ? <Check className="inline size-3" /> : kind === 'missing' ? <X className="inline size-3" /> : null}
        skill
      </mark>
      {label}
    </span>
  )
  return (
    <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
      {personal ? (
        <>
          {item('matched', 'You have it')}
          {item('missing', 'You are missing it')}
          {item('neutral', 'Other skill')}
        </>
      ) : (
        item('neutral', 'Skill mentioned in the job')
      )}
    </p>
  )
}
