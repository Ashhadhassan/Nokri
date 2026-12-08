import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { Target } from 'lucide-react'
import { errorMessage, type MatchResult } from '../api/client'
import { PageHeader } from '../components/layout/PageHeader'
import { Button, Card, EmptyState, ErrorBox, Input, Skeleton, Textarea, useToast } from '../components/ui'
import { buildMatchBody, useMatch } from '../features/match/api'
import { MatchResultCard } from '../features/match/MatchResultCard'
import { plural, years } from '../lib/format'
import { useProfile } from '../state/profile'
import { useEngine } from '../state/settings'

interface Job {
  title: string
  description: string
}

export default function MatchPage() {
  const profile = useProfile()
  const [engine] = useEngine()
  const toast = useToast()
  const match = useMatch()
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [formError, setFormError] = useState<string | null>(null)
  const [lastJob, setLastJob] = useState<Job | null>(null)
  const [result, setResult] = useState<MatchResult | null>(null)
  const rerunAfterEdit = useRef(false)
  const errId = useId()

  const run = (job: Job) => {
    setLastJob(job)
    match.mutate(buildMatchBody(profile.requestBody(), job, engine), { onSuccess: setResult })
  }

  // After a what-if "Add", re-run once the profile store has the new skill.
  const skills = profile.profile?.skills
  useEffect(() => {
    if (rerunAfterEdit.current && lastJob) {
      rerunAfterEdit.current = false
      match.mutate(buildMatchBody(profile.requestBody(), lastJob, engine), { onSuccess: setResult })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only skills changes should trigger this
  }, [skills])

  if (!profile.profile) return null // RequireProfile guards the route
  const p = profile.profile

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (description.trim().length < 30) {
      setFormError(description.trim() ? 'Paste the full job description (at least a few sentences).' : 'Paste a job description to check.')
      return
    }
    setFormError(null)
    run({ title, description })
  }

  const addSkill = (skill: string) => {
    rerunAfterEdit.current = true
    profile.addSkill(skill)
    toast(`Added ${skill} to your profile`, 'success')
  }

  return (
    <>
      <PageHeader title="Check one job" subtitle="Paste a job ad to see how well you fit and what is missing." />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
        <Card className="p-5 lg:sticky lg:top-20">
          <form onSubmit={submit} noValidate className="space-y-4">
            <Input label="Job title" hint="(optional)" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Backend Engineer" maxLength={200} />
            <div>
              <Textarea
                label="Job description"
                required
                rows={10}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Paste the full job description here…"
                aria-invalid={formError ? true : undefined}
                aria-describedby={formError ? errId : undefined}
                className="resize-y"
              />
              {formError && (
                <p id={errId} className="mt-1.5 text-sm text-fit-weak">
                  {formError}
                </p>
              )}
            </div>
            <Button type="submit" className="w-full" loading={match.isPending}>
              Check fit
            </Button>
            <p className="text-xs text-muted">
              Using your profile: {plural(p.skills.length, 'skill')}, {years(p.experienceYears)} of experience.{' '}
              <Link to="/profile" className="font-medium text-brand underline-offset-2 hover:underline">
                Edit profile
              </Link>
            </p>
          </form>
        </Card>

        <div className="space-y-4" aria-live="polite">
          {match.isError && (
            <ErrorBox onRetry={lastJob ? () => run(lastJob) : undefined}>{errorMessage(match.error)}</ErrorBox>
          )}
          {result ? (
            <MatchResultCard result={result} jobTitle={lastJob?.title ?? ''} updating={match.isPending} onAddSkill={addSkill} />
          ) : match.isPending ? (
            <Card className="space-y-4 p-5" aria-busy="true" aria-label="Checking fit">
              <div className="flex justify-between">
                <Skeleton className="h-6 w-48" />
                <Skeleton className="h-7 w-24 rounded-full" />
              </div>
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-3/4" />
              <Skeleton className="h-24 w-full" />
            </Card>
          ) : (
            !match.isError && (
              <EmptyState icon={<Target className="size-8" aria-hidden />} title="Your result will appear here">
                You will get a fit band, a score breakdown, and the skills you have and are missing for this job.
              </EmptyState>
            )
          )}
        </div>
      </div>
    </>
  )
}
