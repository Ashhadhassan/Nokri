/**
 * One place for the three ways a resume comes in (file, pasted text, sample).
 * On success it fills the profile store, shows a toast and opens the jobs page.
 */
import { useMutation } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import type { ParsedResume } from '../../api/client'
import { useToast } from '../../components/ui'
import { plural } from '../../lib/format'
import { useProfile } from '../../state/profile'
import { fetchSample, parseFile, parseText } from './api'

export interface Sample {
  id: string
  label: string
  file: string
}

export const SAMPLES: Sample[] = [
  { id: 'backend', label: 'Backend engineer', file: 'resume_backend_engineer.txt' },
  { id: 'analyst', label: 'Data analyst', file: 'resume_data_analyst.txt' },
  { id: 'nurse', label: 'Registered nurse', file: 'resume_registered_nurse.txt' },
]

type Source = { kind: 'file'; file: File } | { kind: 'text'; text: string } | { kind: 'sample'; sample: Sample }

export function useResumeIntake({ redirectTo = '/jobs' }: { redirectTo?: string } = {}) {
  const profile = useProfile()
  const toast = useToast()
  const navigate = useNavigate()

  return useMutation({
    mutationFn: async (src: Source): Promise<{ parsed: ParsedResume; fileName?: string }> => {
      if (src.kind === 'file') return { parsed: await parseFile(src.file), fileName: src.file.name }
      if (src.kind === 'text') return { parsed: await parseText(src.text) }
      const text = await fetchSample(src.sample.file)
      return { parsed: await parseText(text), fileName: src.sample.file }
    },
    onSuccess: ({ parsed, fileName }) => {
      profile.setFromParsed(parsed, fileName)
      const n = parsed.skills?.length ?? 0
      toast(n ? `Resume read: ${plural(n, 'skill')} found` : 'Resume read. Add your skills on the profile page.', 'success')
      void navigate(redirectTo)
    },
  })
}
