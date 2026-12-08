/** Client-side checks before a resume is sent to /parse. They mirror the API's own limits. */

export const MAX_FILE_BYTES = 2 * 1024 * 1024
export const MAX_TEXT_CHARS = 50_000
export const MIN_TEXT_CHARS = 40
export const ACCEPTED_EXTENSIONS = ['.pdf', '.docx', '.txt'] as const
export const ACCEPT_ATTR =
  '.pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain'

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

/** Returns an error message, or null when the file can be uploaded. */
export function validateResumeFile(file: File): string | null {
  const name = file.name.toLowerCase()
  const ext = name.includes('.') ? name.slice(name.lastIndexOf('.')) : ''
  if (!(ACCEPTED_EXTENSIONS as readonly string[]).includes(ext)) {
    if (ext === '.doc') return 'Old .doc files are not supported. Save it as .docx or PDF and try again.'
    return `"${file.name}" is not a supported file. Upload a PDF, DOCX or TXT file.`
  }
  if (file.size === 0) return `"${file.name}" is empty. Choose another file.`
  if (file.size > MAX_FILE_BYTES) {
    return `"${file.name}" is ${formatBytes(file.size)}. The limit is 2 MB. Try exporting a smaller PDF or paste the text instead.`
  }
  return null
}

export function validateResumeText(text: string): string | null {
  const t = text.trim()
  if (!t) return 'Paste your resume text first.'
  if (t.length < MIN_TEXT_CHARS) return 'That is too short to be a resume. Paste the full text.'
  if (t.length > MAX_TEXT_CHARS) return `That is ${t.length.toLocaleString()} characters. The limit is 50,000.`
  return null
}

export const wordCount = (text: string) => (text.trim() ? text.trim().split(/\s+/).length : 0)
