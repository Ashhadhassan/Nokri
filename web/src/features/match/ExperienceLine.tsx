import { AlertTriangle, CircleCheck, CircleHelp, Info } from 'lucide-react'
import type { Schemas } from '../../api/client'
import { cn } from '../../lib/cn'
import { num, requiredRange } from './format'

type ExperienceFit = Schemas['ExperienceFit']

const STATUS = {
  meets: { icon: CircleCheck, label: 'Meets the requirement', cls: 'text-fit-strong' },
  below: { icon: AlertTriangle, label: 'Below the range', cls: 'text-fit-partial' },
  above: { icon: Info, label: 'Above the range', cls: 'text-fit-good' },
  unknown: { icon: CircleHelp, label: 'Could not compare', cls: 'text-muted' },
} as const

/** "Requires 5–15 yrs · you have 6", with a status icon and a text label. */
export function ExperienceLine({ experience }: { experience: ExperienceFit }) {
  const range = requiredRange(experience.required_min, experience.required_max)
  const st = STATUS[experience.status ?? 'unknown']
  const Icon = st.icon
  const you = experience.candidate_years != null ? `you have ${num(experience.candidate_years)}` : 'your experience is not set'
  return (
    <div className="flex items-start gap-2.5 text-sm">
      <Icon className={cn('mt-0.5 size-4 shrink-0', st.cls)} aria-hidden />
      <p>
        <span className="font-medium">{range ? `Requires ${range}` : 'No experience requirement found'}</span>
        <span className="text-muted"> · {you}</span>
        <span className={cn('ml-2 inline-block whitespace-nowrap text-xs font-semibold', st.cls)}>{st.label}</span>
      </p>
    </div>
  )
}
