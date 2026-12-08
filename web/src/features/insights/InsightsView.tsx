import { useCallback, useMemo, useState } from 'react'
import { Link } from 'react-router'
import { Pencil } from 'lucide-react'
import { Card, CardHeader, SkillList, useToast } from '../../components/ui'
import { useProfile } from '../../state/profile'
import { plural, years } from '../../lib/format'
import { GapRoadmap } from './GapRoadmap'
import { useDebouncedValue, useGaps, useWhatIf } from './hooks'
import { MAX_WHAT_IF, visibleGaps } from './logic'
import { WhatIfSimulator } from './WhatIfSimulator'

export function InsightsView() {
  const { profile, addSkill } = useProfile()
  const toast = useToast()
  const skills = useMemo(() => profile?.skills ?? [], [profile?.skills])
  const gaps = useGaps()
  const [ticked, setTicked] = useState<string[]>([])
  const debounced = useDebouncedValue(ticked, 400)
  const { before, after, active } = useWhatIf(debounced)

  const shown = useMemo(() => visibleGaps(gaps.data?.gaps ?? [], skills), [gaps.data, skills])
  const jobTitles = useMemo(() => new Map((before.data?.jobs ?? []).map((j) => [j.job_id, j.title])), [before.data])

  const toggle = useCallback(
    (skill: string) =>
      setTicked((t) => (t.includes(skill) ? t.filter((s) => s !== skill) : t.length >= MAX_WHAT_IF ? t : [...t, skill])),
    [],
  )

  const know = (skill: string) => {
    addSkill(skill)
    setTicked((t) => t.filter((s) => s !== skill))
    toast(`Added ${skill} to your profile`, 'success')
  }

  const apply = () => {
    ticked.forEach(addSkill)
    toast(`Added ${plural(ticked.length, 'skill')} to your profile`, 'success')
    setTicked([])
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start">
      <div className="min-w-0 space-y-6">
        <GapRoadmap
          gaps={shown}
          analyzed={gaps.data?.analyzed_jobs ?? 0}
          loading={gaps.isPending}
          refreshing={gaps.isFetching && !gaps.isPending}
          error={gaps.error}
          onRetry={() => gaps.refetch()}
          ticked={ticked}
          onToggle={toggle}
          onKnow={know}
          jobTitles={jobTitles}
        />
        <WhatIfSimulator
          ticked={ticked}
          onUntick={toggle}
          onApply={apply}
          before={before}
          after={after}
          active={active && ticked.length > 0}
          settling={ticked !== debounced}
        />
      </div>
      <Card className="order-first lg:order-none lg:sticky lg:top-20">
        <CardHeader
          title="Your skills"
          subtitle={`${plural(skills.length, 'skill')}${profile?.experienceYears != null ? ` · ${years(profile.experienceYears)} experience` : ''}`}
          action={
            <Link
              to="/profile"
              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-sm font-medium text-brand hover:bg-brand-soft"
            >
              <Pencil className="size-3.5" aria-hidden />
              Edit
            </Link>
          }
        />
        <div className="p-5">
          <SkillList skills={skills} empty="No skills yet. Add some on your profile." />
        </div>
      </Card>
    </div>
  )
}
