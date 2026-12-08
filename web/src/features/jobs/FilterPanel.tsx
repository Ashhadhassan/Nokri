import { useEffect, useId, useRef, useState, type InputHTMLAttributes } from 'react'
import type { FacetCount } from './types'
import { Input, Select } from '../../components/ui'
import { MIN_FIT_OPTIONS, type JobParams, type TextFilterKey } from './params'

/**
 * Text input that keeps its own value while typing and commits it after `delay` ms.
 * When the committed value changes from outside (back button, "clear"), it follows.
 */
export function DebouncedInput({
  value,
  onCommit,
  delay = 300,
  ...rest
}: { value: string; onCommit: (v: string) => void; delay?: number; label?: string } & Omit<
  InputHTMLAttributes<HTMLInputElement>,
  'value' | 'onChange'
>) {
  const [draft, setDraft] = useState(value)
  const [seen, setSeen] = useState(value)
  if (value !== seen) {
    // External change: adopt it (React's "adjust state during render" pattern).
    setSeen(value)
    setDraft(value)
  }
  const commit = useRef(onCommit)
  useEffect(() => {
    commit.current = onCommit
  })
  useEffect(() => {
    if (draft.trim() === value.trim()) return
    const t = setTimeout(() => commit.current(draft), delay)
    return () => clearTimeout(t)
  }, [draft, value, delay])
  return (
    <Input
      {...rest}
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' && draft.trim() !== value.trim()) onCommit(draft)
      }}
    />
  )
}

const TEXT_FILTERS: { key: Exclude<TextFilterKey, 'q'>; label: string; placeholder: string }[] = [
  { key: 'location', label: 'Location', placeholder: 'e.g. London' },
  { key: 'company', label: 'Company', placeholder: 'e.g. Tencent' },
  { key: 'role', label: 'Role', placeholder: 'e.g. DevOps Engineer' },
]

export function FilterPanel({
  mode,
  params,
  facets,
  onChange,
  onClear,
  activeCount,
  inDrawer = false,
}: {
  mode: 'rank' | 'browse'
  params: JobParams
  facets?: Record<string, FacetCount[]>
  onChange: (patch: Partial<JobParams>) => void
  onClear: () => void
  activeCount: number
  /** The drawer already has a "Filters" title. */
  inDrawer?: boolean
}) {
  const uid = useId()
  return (
    <div className="space-y-5">
      <div className={inDrawer ? (activeCount > 0 ? 'flex justify-end' : 'hidden') : 'flex items-center justify-between'}>
        {!inDrawer && <h2 className="text-sm font-semibold uppercase tracking-wide text-muted">Filters</h2>}
        {activeCount > 0 && (
          <button type="button" onClick={onClear} className="text-sm font-medium text-brand hover:underline">
            Clear all
          </button>
        )}
      </div>
      {TEXT_FILTERS.map(({ key, label, placeholder }) => {
        const listId = `${uid}-${key}`
        return (
          <div key={key}>
            <DebouncedInput
              label={label}
              value={params[key]}
              placeholder={placeholder}
              list={listId}
              autoComplete="off"
              onCommit={(v) => onChange({ [key]: v })}
            />
            <datalist id={listId}>
              {(facets?.[key] ?? []).map((f) => (
                <option key={f.value} value={f.value}>{`${f.value} (${f.count})`}</option>
              ))}
            </datalist>
          </div>
        )
      })}
      {mode === 'rank' && (
        <>
          <Select
            label="Minimum fit"
            value={params.minFit}
            onChange={(e) => onChange({ minFit: e.target.value as JobParams['minFit'] })}
          >
            {MIN_FIT_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
          <fieldset>
            <legend className="mb-1.5 block text-sm font-medium">Experience</legend>
            <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-line bg-surface p-3 text-sm hover:bg-surface-2">
              <input
                type="checkbox"
                role="switch"
                aria-checked={params.hideAbove}
                checked={params.hideAbove}
                onChange={(e) => onChange({ hideAbove: e.target.checked })}
                className="mt-0.5 size-4 accent-[var(--brand)]"
              />
              <span>
                Hide jobs above my experience
                <span className="mt-0.5 block text-xs text-muted">Only show jobs whose minimum years you meet.</span>
              </span>
            </label>
          </fieldset>
        </>
      )}
    </div>
  )
}
