import { useState, type FormEvent } from 'react'
import { Plus, RotateCcw } from 'lucide-react'
import { Badge, Button, Card, CardHeader, Input, SkillChip, useToast } from '../../components/ui'
import { plural } from '../../lib/format'
import { useProfile } from '../../state/profile'

/** Detected skills as removable chips, plus add and reset. Changes persist in the profile store. */
export function SkillsEditor() {
  const { profile, addSkill, removeSkill, resetSkills, edited } = useProfile()
  const toast = useToast()
  const [draft, setDraft] = useState('')
  const [note, setNote] = useState<string | null>(null)
  if (!profile) return null
  const skills = profile.skills
  const skillsEdited = edited && (skills.length !== profile.parsedSkills.length || skills.some((s) => !profile.parsedSkills.includes(s)))

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const s = draft.trim()
    if (!s) return
    if (skills.some((x) => x.toLowerCase() === s.toLowerCase())) {
      setNote(`${s} is already in your skills.`)
      return
    }
    addSkill(s)
    setDraft('')
    setNote(`Added ${s}.`)
  }

  return (
    <Card>
      <CardHeader
        title="Skills"
        subtitle={`${plural(skills.length, 'skill')} · ${plural(profile.parsedSkills.length, 'skill')} detected in your resume`}
        action={skillsEdited ? <Badge className="bg-brand-soft text-brand">Edited</Badge> : undefined}
      />
      <div className="space-y-5 p-5">
        {skills.length ? (
          <ul className="flex flex-wrap gap-1.5" aria-label="Your skills">
            {skills.map((s) => (
              <li key={s}>
                <SkillChip
                  skill={s}
                  onRemove={() => {
                    removeSkill(s)
                    setNote(`Removed ${s}.`)
                  }}
                />
              </li>
            ))}
          </ul>
        ) : (
          <p className="rounded-lg border border-dashed border-line px-4 py-6 text-center text-sm text-muted">
            No skills yet. Add the skills you want to be matched on.
          </p>
        )}

        <form onSubmit={submit} className="flex items-end gap-2">
          <div className="flex-1">
            <Input
              label="Add a skill"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="e.g. Kubernetes"
              autoComplete="off"
              maxLength={60}
            />
          </div>
          <Button type="submit" variant="secondary" disabled={!draft.trim()} aria-label="Add skill">
            <Plus className="size-4" aria-hidden />
            <span className="hidden sm:inline">Add</span>
          </Button>
        </form>

        <div className="flex min-h-8 flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-muted" aria-live="polite">
            {note ?? 'Press Enter to add. Your edits are used for every match.'}
          </p>
          {skillsEdited && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                resetSkills()
                setNote(null)
                toast('Skills reset to what we detected')
              }}
            >
              <RotateCcw className="size-3.5" aria-hidden />
              Reset to detected
            </Button>
          )}
        </div>
      </div>
    </Card>
  )
}
