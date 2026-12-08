import { useMutation } from '@tanstack/react-query'
import { api, unwrap, type EngineName, type MatchResult, type Schemas } from '../../api/client'

export type MatchBody = Schemas['MatchRequest']

export function buildMatchBody(
  profileBody: { resume_text: string; skills_override?: string[]; experience_years?: number },
  job: { title: string; description: string },
  engine: EngineName | '',
): MatchBody {
  return {
    ...profileBody,
    job_description: job.description.trim(),
    job_title: job.title.trim() || null,
    ...(engine ? { model: engine } : {}),
  }
}

/** One resume against one pasted job description. */
export function useMatch() {
  return useMutation<MatchResult, Error, MatchBody>({
    mutationFn: async (body) => unwrap(await api.POST('/match', { body })),
  })
}
