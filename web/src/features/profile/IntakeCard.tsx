import { useEffect, useId, useRef, useState, type Ref } from 'react'
import { ClipboardPaste, Sparkles } from 'lucide-react'
import { Button, ErrorBox, Textarea } from '../../components/ui'
import { cn } from '../../lib/cn'
import { ParseError } from './ParseError'
import { UploadZone } from './UploadZone'
import { SAMPLES, useResumeIntake } from './useResumeIntake'
import { MAX_TEXT_CHARS, validateResumeText } from './validate'

/** Upload zone, paste-text panel and sample loader: every way to get a resume in. */
export function IntakeCard({ inputRef }: { inputRef?: Ref<HTMLInputElement> }) {
  const intake = useResumeIntake()
  const [clientError, setClientError] = useState<string | null>(null)
  const [pasteOpen, setPasteOpen] = useState(false)
  const [text, setText] = useState('')
  const [sampleId, setSampleId] = useState(SAMPLES[0].id)
  const textRef = useRef<HTMLTextAreaElement>(null)
  const sampleGroup = useId()
  const busy = intake.isPending
  const kind = intake.variables?.kind

  useEffect(() => {
    if (pasteOpen) textRef.current?.focus()
  }, [pasteOpen])

  const run = (src: Parameters<typeof intake.mutate>[0]) => {
    setClientError(null)
    intake.mutate(src)
  }

  const analyse = () => {
    const problem = validateResumeText(text)
    if (problem) {
      intake.reset()
      setClientError(problem)
      return
    }
    run({ kind: 'text', text })
  }

  return (
    <div className="rounded-2xl border border-line bg-surface p-4 shadow-[var(--shadow-card)] sm:p-6">
      <UploadZone
        inputRef={inputRef}
        busy={busy && kind === 'file'}
        disabled={busy}
        onFile={(file) => run({ kind: 'file', file })}
        onInvalid={(msg) => {
          intake.reset()
          setClientError(msg)
        }}
      />

      <div className="mt-4 space-y-3 empty:hidden" aria-live="polite">
        {clientError && <ErrorBox>{clientError}</ErrorBox>}
        {intake.isError && <ParseError error={intake.error} onPaste={() => setPasteOpen(true)} />}
      </div>

      <div className="my-5 flex items-center gap-3 text-xs font-medium uppercase tracking-wider text-muted" aria-hidden>
        <span className="h-px flex-1 bg-line" />
        or
        <span className="h-px flex-1 bg-line" />
      </div>

      {pasteOpen ? (
        <div className="space-y-3">
          <Textarea
            ref={textRef}
            label="Resume text"
            hint="(plain text is fine)"
            rows={8}
            value={text}
            maxLength={MAX_TEXT_CHARS}
            onChange={(e) => setText(e.target.value)}
            placeholder="Paste the full text of your resume here…"
            className="resize-y"
          />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs text-muted tabular-nums">{text.length.toLocaleString()} / 50,000 characters</span>
            <div className="flex gap-2">
              <Button variant="ghost" onClick={() => setPasteOpen(false)} disabled={busy}>
                Cancel
              </Button>
              <Button onClick={analyse} loading={busy && kind === 'text'} disabled={busy}>
                Analyse resume
              </Button>
            </div>
          </div>
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <Button variant="secondary" size="lg" onClick={() => setPasteOpen(true)} disabled={busy}>
            <ClipboardPaste className="size-4" aria-hidden />
            Paste text instead
          </Button>
          <Button
            variant="secondary"
            size="lg"
            onClick={() => run({ kind: 'sample', sample: SAMPLES.find((s) => s.id === sampleId)! })}
            loading={busy && kind === 'sample'}
            disabled={busy}
          >
            {!(busy && kind === 'sample') && <Sparkles className="size-4 text-brand" aria-hidden />}
            Try a sample resume
          </Button>
        </div>
      )}

      {!pasteOpen && (
        <fieldset className="mt-3 flex flex-wrap items-center justify-center gap-1.5 text-xs sm:justify-end">
          <legend className="sr-only">Sample resume to try</legend>
          <span className="mr-0.5 text-muted" aria-hidden>
            Sample:
          </span>
          {SAMPLES.map((s) => (
            <label
              key={s.id}
              className={cn(
                'cursor-pointer rounded-full border px-2.5 py-1 font-medium transition has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-brand/40',
                sampleId === s.id ? 'border-brand bg-brand-soft text-brand' : 'border-line text-muted hover:text-ink',
              )}
            >
              <input
                type="radio"
                name={sampleGroup}
                value={s.id}
                checked={sampleId === s.id}
                onChange={() => setSampleId(s.id)}
                className="sr-only"
              />
              {s.label}
            </label>
          ))}
        </fieldset>
      )}
    </div>
  )
}
