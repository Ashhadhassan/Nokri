import { CircleCheck, CircleDot, CircleMinus, CircleX } from 'lucide-react'
import type { FitBand } from '../../api/client'
import { FIT_CLASS, FIT_LABEL } from '../../lib/fit'
import { cn } from '../../lib/cn'

const ICON = { strong: CircleCheck, good: CircleDot, partial: CircleMinus, weak: CircleX }

/** Band label with icon (never colour alone). `title` shows the raw score on hover. */
export function FitBadge({ band, score, size = 'md' }: { band: FitBand; score?: number; size?: 'sm' | 'md' }) {
  const Icon = ICON[band]
  const c = FIT_CLASS[band]
  return (
    <span
      title={score != null ? `Raw score ${score.toFixed(1)}/100` : undefined}
      className={cn(
        'inline-flex shrink-0 items-center gap-1 rounded-full font-semibold',
        c.bg,
        c.text,
        size === 'sm' ? 'px-2 py-0.5 text-xs' : 'px-2.5 py-1 text-sm',
      )}
    >
      <Icon className={size === 'sm' ? 'size-3.5' : 'size-4'} aria-hidden />
      {FIT_LABEL[band]}
    </span>
  )
}
