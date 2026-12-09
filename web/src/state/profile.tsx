/**
 * The user's resume profile, shared by every page.
 *
 * Privacy: kept in sessionStorage (this browser tab only, cleared when it closes),
 * never sent anywhere except the API calls the user triggers.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import type { ParsedResume } from '../api/client'

const KEY = 'nokri.profile.v1'

export interface Profile {
  resumeText: string
  fileName?: string
  /** Skills extracted by /parse, before user edits. */
  parsedSkills: string[]
  /** Skills after user edits; sent as skills_override when it differs from parsedSkills. */
  skills: string[]
  parsedYears: number | null
  experienceYears: number | null
}

interface ProfileCtx {
  profile: Profile | null
  hasProfile: boolean
  setFromParsed: (parsed: ParsedResume, fileName?: string) => void
  setSkills: (skills: string[]) => void
  addSkill: (skill: string) => void
  removeSkill: (skill: string) => void
  resetSkills: () => void
  setExperienceYears: (years: number | null) => void
  clear: () => void
  /** Fields to spread into /match, /rank and /insights/gaps bodies. */
  requestBody: () => { resume_text: string; skills_override?: string[]; experience_years?: number }
  /** True when the user changed skills or years from what was parsed. */
  edited: boolean
}

const Ctx = createContext<ProfileCtx | null>(null)

function load(): Profile | null {
  try {
    const raw = sessionStorage.getItem(KEY)
    return raw ? (JSON.parse(raw) as Profile) : null
  } catch {
    return null
  }
}

const sameSet = (a: string[], b: string[]) => a.length === b.length && a.every((s) => b.includes(s))

export function ProfileProvider({ children }: { children: ReactNode }) {
  const [profile, setProfile] = useState<Profile | null>(load)

  useEffect(() => {
    if (profile) sessionStorage.setItem(KEY, JSON.stringify(profile))
    else sessionStorage.removeItem(KEY)
  }, [profile])

  const setFromParsed = useCallback((p: ParsedResume, fileName?: string) => {
    const skills = p.skills ?? []
    const yrs = p.experience_years ?? null
    setProfile({ resumeText: p.raw_text, fileName, parsedSkills: skills, skills, parsedYears: yrs, experienceYears: yrs })
  }, [])

  const update = useCallback((fn: (p: Profile) => Profile) => setProfile((p) => (p ? fn(p) : p)), [])

  const value = useMemo<ProfileCtx>(() => {
    const edited = !!profile && (!sameSet(profile.skills, profile.parsedSkills) || profile.experienceYears !== profile.parsedYears)
    return {
      profile,
      hasProfile: !!profile,
      edited,
      setFromParsed,
      setSkills: (skills) => update((p) => ({ ...p, skills: [...new Set(skills)] })),
      addSkill: (skill) => {
        const s = skill.trim()
        if (s) update((p) => (p.skills.some((x) => x.toLowerCase() === s.toLowerCase()) ? p : { ...p, skills: [...p.skills, s] }))
      },
      removeSkill: (skill) => update((p) => ({ ...p, skills: p.skills.filter((s) => s !== skill) })),
      resetSkills: () => update((p) => ({ ...p, skills: p.parsedSkills, experienceYears: p.parsedYears })),
      setExperienceYears: (years) => update((p) => ({ ...p, experienceYears: years })),
      clear: () => setProfile(null),
      requestBody: () => {
        if (!profile) throw new Error('No resume loaded')
        const body: { resume_text: string; skills_override?: string[]; experience_years?: number } = {
          resume_text: profile.resumeText,
        }
        if (!sameSet(profile.skills, profile.parsedSkills)) body.skills_override = profile.skills
        if (profile.experienceYears != null) body.experience_years = profile.experienceYears
        return body
      },
    }
  }, [profile, setFromParsed, update])

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useProfile(): ProfileCtx {
  const v = useContext(Ctx)
  if (!v) throw new Error('useProfile must be used inside <ProfileProvider>')
  return v
}
