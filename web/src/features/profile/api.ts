/** Track B API hooks for parsing and reviewing a resume. */
import { useMutation, useQuery } from '@tanstack/react-query'
import { api, unwrap, type ParsedResume, type ReviewResponse } from '../../api/client'

/** /parse is multipart/form-data, so build the FormData ourselves. */
async function parseForm(form: FormData): Promise<ParsedResume> {
  return unwrap(
    await api.POST('/parse', {
      body: {},
      bodySerializer: () => form,
    }),
  )
}

export function parseText(text: string): Promise<ParsedResume> {
  const form = new FormData()
  form.append('text', text)
  return parseForm(form)
}

export function parseFile(file: File): Promise<ParsedResume> {
  const form = new FormData()
  form.append('file', file, file.name)
  return parseForm(form)
}

export interface ParseTextInput {
  text: string
  /** Shown on the profile page as the resume's source, e.g. a sample's file name. */
  fileName?: string
}

export function useParseText() {
  return useMutation({ mutationFn: ({ text }: ParseTextInput) => parseText(text) })
}

export function useParseFile() {
  return useMutation({ mutationFn: (file: File) => parseFile(file) })
}

/** Rule-based resume health check. Cached per resume text. */
export function useReview(resumeText: string | undefined) {
  return useQuery<ReviewResponse>({
    queryKey: ['resume-review', resumeText],
    enabled: !!resumeText,
    staleTime: Infinity,
    queryFn: async () => unwrap(await api.POST('/resume/review', { body: { resume_text: resumeText! } })),
  })
}

/** Fetch a bundled sample resume from /samples (served from web/public/samples). */
export async function fetchSample(file: string): Promise<string> {
  const res = await fetch(new URL(`/samples/${file}`, window.location.origin).href)
  if (!res.ok) throw new Error('Could not load the sample resume. Try again.')
  return res.text()
}
