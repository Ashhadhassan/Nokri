import { useRef } from 'react'
import { ArrowRight, BarChart3, CheckCircle2, FileUp, ShieldCheck, UserRoundCheck } from 'lucide-react'
import { Button } from '../components/ui'
import { ButtonLink } from '../features/profile/ButtonLink'
import { IntakeCard } from '../features/profile/IntakeCard'
import { plural } from '../lib/format'
import { useProfile } from '../state/profile'

const STEPS = [
  {
    icon: FileUp,
    title: 'Add your resume',
    text: 'Upload a PDF, DOCX or text file. We pick out your skills and years of experience.',
  },
  {
    icon: UserRoundCheck,
    title: 'Check your profile',
    text: 'Add skills we missed or remove ones you do not want to be matched on.',
  },
  {
    icon: BarChart3,
    title: 'See where you fit',
    text: 'Every job gets a clear fit band, a score breakdown and the skills you are missing.',
  },
]

const POINTS = ['Clear fit bands, not mystery scores', 'Edit your skills and watch results change', 'Know exactly what to learn next']

function WelcomeBack({ onReplace }: { onReplace: () => void }) {
  const { profile } = useProfile()
  if (!profile) return null
  const source = profile.fileName ?? 'pasted text'
  return (
    <section
      aria-labelledby="welcome-title"
      className="flex flex-col gap-4 rounded-2xl border border-brand/25 bg-brand-soft px-5 py-4 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="min-w-0">
        <h2 id="welcome-title" className="font-semibold">
          Welcome back
        </h2>
        <p className="mt-0.5 truncate text-sm text-muted">
          Your resume ({source}) is loaded with {plural(profile.skills.length, 'skill')}.
        </p>
      </div>
      <div className="flex shrink-0 flex-wrap gap-2">
        <Button variant="secondary" onClick={onReplace}>
          Replace resume
        </Button>
        <ButtonLink to="/jobs">
          Continue to jobs
          <ArrowRight className="size-4" aria-hidden />
        </ButtonLink>
      </div>
    </section>
  )
}

export default function LandingPage() {
  const { hasProfile } = useProfile()
  const inputRef = useRef<HTMLInputElement>(null)

  const replace = () => {
    const el = inputRef.current
    if (!el) return
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    el.focus({ preventScroll: true })
    el.click()
  }

  return (
    <div className="space-y-12 sm:space-y-16">
      {hasProfile && <WelcomeBack onReplace={replace} />}

      <section className="grid items-start gap-8 pt-2 lg:grid-cols-[1fr_minmax(0,34rem)] lg:gap-14 lg:pt-8" aria-labelledby="hero-title">
        <div className="lg:pt-16">
          <p className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-1 text-xs font-medium text-muted">
            <ShieldCheck className="size-3.5 text-fit-strong" aria-hidden />
            Free, private, no sign-up
          </p>
          <h1 id="hero-title" className="mt-4 text-4xl font-bold leading-[1.1] tracking-tight text-balance sm:text-5xl">
            See the jobs you fit best <span className="text-brand">and the skills to learn next.</span>
          </h1>
          <p className="mt-4 max-w-xl text-lg text-muted text-pretty">
            Drop in your resume. Nokri reads your skills and experience, scores you against every job and explains each
            match in plain words.
          </p>
          <ul className="mt-6 space-y-2.5">
            {POINTS.map((p) => (
              <li key={p} className="flex items-center gap-2.5 text-sm font-medium">
                <CheckCircle2 className="size-5 shrink-0 text-fit-strong" aria-hidden />
                {p}
              </li>
            ))}
          </ul>
        </div>
        <IntakeCard inputRef={inputRef} />
      </section>

      <section aria-labelledby="how-title">
        <h2 id="how-title" className="text-sm font-semibold uppercase tracking-wider text-muted">
          How it works
        </h2>
        <ol className="mt-4 grid gap-4 sm:grid-cols-3">
          {STEPS.map(({ icon: Icon, title, text }, i) => (
            <li key={title} className="rounded-[var(--radius-card)] border border-line bg-surface p-5">
              <div className="flex items-center gap-3">
                <span className="flex size-9 items-center justify-center rounded-xl bg-brand-soft text-brand" aria-hidden>
                  <Icon className="size-5" />
                </span>
                <span className="font-mono text-xs font-semibold text-muted">Step {i + 1}</span>
              </div>
              <h3 className="mt-3 font-semibold">{title}</h3>
              <p className="mt-1 text-sm text-muted">{text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section
        aria-label="Privacy"
        className="flex items-start gap-3 rounded-[var(--radius-card)] border border-line bg-surface-2/60 px-5 py-4 text-sm"
      >
        <ShieldCheck className="mt-0.5 size-5 shrink-0 text-fit-strong" aria-hidden />
        <p className="text-muted">
          <strong className="font-semibold text-ink">Your resume stays in this tab.</strong> It is sent to the matcher only to
          be read and scored, and is never stored on the server. Close the tab and it is gone.
        </p>
      </section>
    </div>
  )
}
