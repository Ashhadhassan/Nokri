import { ArrowRight, FileText, RefreshCw, Target } from 'lucide-react'
import { Card } from '../../components/ui'
import { useProfile } from '../../state/profile'
import { ButtonLink } from './ButtonLink'
import { wordCount } from './validate'

/** Where the resume came from, plus the next steps. */
export function ResumeSource() {
  const { profile } = useProfile()
  if (!profile) return null
  const words = wordCount(profile.resumeText)

  return (
    <Card className="p-5">
      <h2 className="text-base font-semibold">Resume source</h2>
      <div className="mt-3 flex items-center gap-3 rounded-lg bg-surface-2 p-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-surface text-brand" aria-hidden>
          <FileText className="size-5" />
        </span>
        <div className="min-w-0">
          <p className="truncate text-sm font-medium" title={profile.fileName}>
            {profile.fileName ?? 'Pasted text'}
          </p>
          <p className="text-xs text-muted tabular-nums">{words.toLocaleString()} words</p>
        </div>
      </div>
      <div className="mt-4 grid gap-2">
        <ButtonLink to="/jobs" size="lg">
          Find jobs
          <ArrowRight className="size-4" aria-hidden />
        </ButtonLink>
        <div className="grid grid-cols-2 gap-2 whitespace-nowrap lg:grid-cols-1 [&_a]:px-3 [&_svg]:shrink-0">
          <ButtonLink to="/match" variant="secondary">
            <Target className="size-4" aria-hidden />
            Check one job
          </ButtonLink>
          <ButtonLink to="/" variant="secondary">
            <RefreshCw className="size-4" aria-hidden />
            Replace resume
          </ButtonLink>
        </div>
      </div>
    </Card>
  )
}
