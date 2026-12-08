import { useId, useState } from 'react'
import { Card, CardHeader, Input } from '../../components/ui'
import { years } from '../../lib/format'
import { useProfile } from '../../state/profile'

/** Years of experience, prefilled from the parser and editable. Empty means "unknown". */
export function ExperienceEditor() {
  const { profile, setExperienceYears } = useProfile()
  const current = profile?.experienceYears ?? null
  // What the user is typing (may be invalid mid-edit). null = show the stored value,
  // so outside changes such as "Reset to detected" show up immediately.
  const [draft, setDraft] = useState<string | null>(null)
  const helpId = useId()

  if (!profile) return null
  const parsed = profile.parsedYears
  const value = draft ?? (current == null ? '' : String(current))

  const commit = (raw: string) => {
    setDraft(raw)
    if (raw.trim() === '') return setExperienceYears(null)
    const n = Number(raw)
    if (Number.isFinite(n) && n >= 0 && n <= 60) setExperienceYears(n)
  }
  const n = Number(value)
  const invalid = value !== '' && (!Number.isFinite(n) || n < 0 || n > 60)

  return (
    <Card>
      <CardHeader title="Experience" subtitle="Used to check each job's experience requirement." />
      <div className="p-5">
        <div className="flex items-end gap-3">
          <div className="w-32">
            <Input
              label="Years of experience"
              type="number"
              inputMode="decimal"
              min={0}
              max={60}
              step={0.5}
              value={value}
              onChange={(e) => commit(e.target.value)}
              onBlur={() => !invalid && setDraft(null)}
              aria-invalid={invalid || undefined}
              aria-describedby={helpId}
              className="font-mono tabular-nums"
            />
          </div>
          <span className="pb-2.5 text-sm text-muted">years</span>
        </div>
        <p id={helpId} className={invalid ? 'mt-2 text-sm text-fit-weak' : 'mt-2 text-sm text-muted'}>
          {invalid
            ? 'Enter a number from 0 to 60.'
            : parsed != null
              ? `Detected in your resume: ${years(parsed)}.`
              : 'We could not find this in your resume. Add it for better experience matching.'}
        </p>
      </div>
    </Card>
  )
}
