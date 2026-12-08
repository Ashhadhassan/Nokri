/** TanStack Query hooks for the Insights page. Keys carry the profile overrides and engine. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, unwrap, type EngineName } from '../../api/client'
import { useProfile } from '../../state/profile'
import { useEngine } from '../../state/settings'
import { hashText } from './logic'

export const GAP_TOP_N = 25
export const WHAT_IF_TOP_K = 25

const modelOf = (engine: EngineName | '') => (engine ? { model: engine } : {})

export function useGaps() {
  const { profile, requestBody } = useProfile()
  const [engine] = useEngine()
  const body = profile ? requestBody() : null
  return useQuery({
    queryKey: [
      'insights',
      'gaps',
      {
        text: profile ? hashText(profile.resumeText) : null,
        skills: body?.skills_override ?? null,
        years: body?.experience_years ?? null,
        engine,
        top_n: GAP_TOP_N,
      },
    ],
    queryFn: async () => unwrap(await api.POST('/insights/gaps', { body: { ...body!, top_n: GAP_TOP_N, ...modelOf(engine) } })),
    enabled: !!body,
    // Keep the old list on screen while "I know this" refetches.
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })
}

/** Value that only settles after `ms` without changes (for the what-if ticks). */
export function useDebouncedValue<T>(value: T, ms = 400): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

/**
 * Before/after ranking for the what-if simulator. Both calls send an explicit
 * skills_override (current skills, then current + ticked) so they are scored the same way.
 */
export function useWhatIf(extraSkills: string[]) {
  const { profile } = useProfile()
  const [engine] = useEngine()
  const skills = profile?.skills ?? []
  const base = {
    text: profile ? hashText(profile.resumeText) : null,
    skills,
    years: profile?.experienceYears ?? null,
    engine,
    top_k: WHAT_IF_TOP_K,
  }

  const rank = async (override: string[]) => {
    if (!profile) throw new Error('No resume loaded')
    return unwrap(
      await api.POST('/rank', {
        body: {
          resume_text: profile.resumeText,
          skills_override: override,
          ...(profile.experienceYears != null ? { experience_years: profile.experienceYears } : {}),
          top_k: WHAT_IF_TOP_K,
          ...modelOf(engine),
        },
      }),
    )
  }

  const before = useQuery({
    queryKey: ['insights', 'whatif', 'before', base],
    queryFn: () => rank(skills),
    enabled: !!profile,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })

  const extra = extraSkills.filter((s) => !skills.some((k) => k.toLowerCase() === s.toLowerCase()))
  const after = useQuery({
    queryKey: ['insights', 'whatif', 'after', base, [...extra].sort()],
    queryFn: () => rank([...skills, ...extra]),
    enabled: !!profile && extra.length > 0,
    // Keep the last result visible while the next one loads.
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })

  return { before, after, active: extra.length > 0 }
}
