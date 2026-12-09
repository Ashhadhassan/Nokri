import { cn } from '../../lib/cn'

/** Button look for a router <Link> (a link must not wrap a <button>). Mirrors components/ui/Button. */
export function linkButton(variant: 'primary' | 'secondary' = 'primary', className?: string) {
  return cn(
    'inline-flex h-10 items-center justify-center gap-2 rounded-lg px-4 text-sm font-medium transition',
    variant === 'primary' ? 'bg-brand text-brand-ink shadow-sm hover:opacity-90' : 'border border-line bg-surface text-ink hover:bg-surface-2',
    className,
  )
}
