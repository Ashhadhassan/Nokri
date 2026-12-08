import { forwardRef, useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { cn } from '../../lib/cn'

const control =
  'w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink placeholder:text-muted focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/30'

export function Label({ htmlFor, children, hint }: { htmlFor?: string; children: ReactNode; hint?: string }) {
  return (
    <label htmlFor={htmlFor} className="mb-1.5 block text-sm font-medium">
      {children}
      {hint && <span className="ml-1 font-normal text-muted">{hint}</span>}
    </label>
  )
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & { label?: string; hint?: string }>(
  function Input({ label, hint, className, id, ...rest }, ref) {
    const auto = useId()
    const fid = id ?? auto
    return (
      <div>
        {label && <Label htmlFor={fid} hint={hint}>{label}</Label>}
        <input ref={ref} id={fid} className={cn(control, 'h-10', className)} {...rest} />
      </div>
    )
  },
)

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement> & { label?: string; hint?: string }>(
  function Textarea({ label, hint, className, id, ...rest }, ref) {
    const auto = useId()
    const fid = id ?? auto
    return (
      <div>
        {label && <Label htmlFor={fid} hint={hint}>{label}</Label>}
        <textarea ref={ref} id={fid} className={cn(control, 'py-2 leading-relaxed', className)} {...rest} />
      </div>
    )
  },
)

export function Select({ label, className, id, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement> & { label?: string }) {
  const auto = useId()
  const fid = id ?? auto
  return (
    <div>
      {label && <Label htmlFor={fid}>{label}</Label>}
      <select id={fid} className={cn(control, 'h-10', className)} {...rest}>
        {children}
      </select>
    </div>
  )
}
