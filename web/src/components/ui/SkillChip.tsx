import { Check, Plus, X } from 'lucide-react'
import { cn } from '../../lib/cn'

type Kind = 'matched' | 'missing' | 'neutral'

const KIND: Record<Kind, string> = {
  matched: 'bg-fit-strong-soft text-fit-strong',
  missing: 'bg-fit-weak-soft text-fit-weak',
  neutral: 'bg-surface-2 text-ink',
}

/**
 * A skill pill. `matched` / `missing` carry an icon so state isn't shown by colour alone.
 * Pass onRemove for an editable chip, or onAdd for a "click to add" suggestion.
 */
export function SkillChip({
  skill,
  kind = 'neutral',
  onRemove,
  onAdd,
}: {
  skill: string
  kind?: Kind
  onRemove?: () => void
  onAdd?: () => void
}) {
  const Icon = kind === 'matched' ? Check : kind === 'missing' ? X : null
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium', KIND[kind])}>
      {Icon && <Icon className="size-3" aria-label={kind} />}
      {skill}
      {onRemove && (
        <button type="button" onClick={onRemove} className="-mr-1 rounded-full p-0.5 hover:bg-black/10" aria-label={`Remove ${skill}`}>
          <X className="size-3" />
        </button>
      )}
      {onAdd && (
        <button type="button" onClick={onAdd} className="-mr-1 rounded-full p-0.5 hover:bg-black/10" aria-label={`Add ${skill}`}>
          <Plus className="size-3" />
        </button>
      )}
    </span>
  )
}

export function SkillList({ skills, kind, max, empty }: { skills: string[]; kind?: Kind; max?: number; empty?: string }) {
  if (!skills.length) return <p className="text-sm text-muted">{empty ?? 'None'}</p>
  const shown = max ? skills.slice(0, max) : skills
  return (
    <div className="flex flex-wrap gap-1.5">
      {shown.map((s) => (
        <SkillChip key={s} skill={s} kind={kind} />
      ))}
      {max && skills.length > max && <span className="self-center text-xs text-muted">+{skills.length - max} more</span>}
    </div>
  )
}
