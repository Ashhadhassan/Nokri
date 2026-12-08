import { Link, type LinkProps } from 'react-router'
import { cn } from '../../lib/cn'

/**
 * A router Link that looks like a Button. Avoids nesting <button> inside <a>, which is
 * invalid HTML and announces two controls to screen readers. Mirrors Button's styles;
 * a candidate for components/ui once tracks merge.
 */
const VARIANT = {
  primary: 'bg-brand text-brand-ink hover:opacity-90 shadow-sm',
  secondary: 'bg-surface text-ink border border-line hover:bg-surface-2',
  ghost: 'text-ink hover:bg-surface-2',
}
const SIZE = { sm: 'h-8 px-3 text-sm gap-1.5', md: 'h-10 px-4 text-sm gap-2', lg: 'h-12 px-6 text-base gap-2' }

export function ButtonLink({
  variant = 'primary',
  size = 'md',
  className,
  ...rest
}: LinkProps & { variant?: keyof typeof VARIANT; size?: keyof typeof SIZE }) {
  return (
    <Link
      className={cn('inline-flex items-center justify-center rounded-lg font-medium transition', VARIANT[variant], SIZE[size], className)}
      {...rest}
    />
  )
}
