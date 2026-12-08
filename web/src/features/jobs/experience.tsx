import { CircleAlert, CircleCheck, CircleHelp, TrendingUp } from 'lucide-react'
import type { ExperienceFit } from './types'
import { cn } from '../../lib/cn'
import { experienceHint } from './experienceText'

export function ExperienceHint({ fit, raw, className }: { fit?: ExperienceFit | null; raw?: string | null; className?: string }) {
  const hint = experienceHint(fit, raw)
  if (!hint) return null
  const Icon = hint.tone === 'ok' ? CircleCheck : hint.tone === 'warn' ? CircleAlert : fit?.status === 'above' ? TrendingUp : CircleHelp
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 text-xs font-medium',
        hint.tone === 'ok' && 'text-fit-strong',
        hint.tone === 'warn' && 'text-fit-partial',
        hint.tone === 'info' && 'text-muted',
        className,
      )}
    >
      <Icon className="size-3.5 shrink-0" aria-hidden />
      {hint.text}
    </span>
  )
}
