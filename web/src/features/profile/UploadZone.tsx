import { useState, type DragEvent, type Ref } from 'react'
import { FileUp, Loader2 } from 'lucide-react'
import { cn } from '../../lib/cn'
import { ACCEPT_ATTR, validateResumeFile } from './validate'

/**
 * Large drag-and-drop target. The whole zone is the <label> of a visually hidden file
 * input, so click, keyboard (Tab then Enter/Space) and screen readers all work.
 */
export function UploadZone({
  onFile,
  onInvalid,
  busy,
  disabled,
  inputRef,
}: {
  onFile: (file: File) => void
  onInvalid: (message: string) => void
  /** Show the "reading" state. */
  busy?: boolean
  /** Ignore input, e.g. while another source is being parsed. */
  disabled?: boolean
  inputRef?: Ref<HTMLInputElement>
}) {
  const [over, setOver] = useState(false)
  const off = busy || disabled

  const take = (files: FileList | null | undefined) => {
    const file = files?.[0]
    if (!file) return
    if (files && files.length > 1) return onInvalid('Drop one file at a time.')
    const problem = validateResumeFile(file)
    if (problem) onInvalid(problem)
    else onFile(file)
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setOver(false)
    if (!off) take(e.dataTransfer.files)
  }

  return (
    <label
      onDragOver={(e) => {
        e.preventDefault()
        if (!off) setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
      className={cn(
        'group relative flex min-h-56 cursor-pointer flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed px-6 py-10 text-center transition sm:min-h-64',
        'focus-within:border-brand focus-within:ring-4 focus-within:ring-brand/20',
        over ? 'border-brand bg-brand-soft' : 'border-line bg-surface-2/50 hover:border-brand/60 hover:bg-brand-soft/40',
        busy && 'cursor-progress',
        disabled && !busy && 'cursor-not-allowed opacity-60',
      )}
    >
      <input
        ref={inputRef}
        type="file"
        aria-label="Upload resume"
        accept={ACCEPT_ATTR}
        disabled={off}
        className="sr-only"
        onChange={(e) => {
          take(e.currentTarget.files)
          e.currentTarget.value = '' // allow choosing the same file again after an error
        }}
      />
      <span
        className={cn(
          'flex size-14 items-center justify-center rounded-2xl bg-brand-soft text-brand transition',
          over && 'scale-110',
        )}
        aria-hidden
      >
        {busy ? <Loader2 className="size-7 animate-spin" /> : <FileUp className="size-7" />}
      </span>
      {busy ? (
        <span className="text-base font-semibold" aria-live="polite">
          Reading your resume…
        </span>
      ) : (
        <>
          <span className="text-base font-semibold sm:text-lg">
            {over ? 'Drop to upload' : 'Drop your resume here'}
          </span>
          <span className="text-sm text-muted">
            or <span className="font-medium text-brand underline-offset-2 group-hover:underline">browse your files</span>
          </span>
        </>
      )}
      <span className="text-xs text-muted">PDF, DOCX or TXT · up to 2 MB</span>
    </label>
  )
}
