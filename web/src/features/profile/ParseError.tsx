import { ScanText } from 'lucide-react'
import { errorMessage } from '../../api/client'
import { ErrorBox } from '../../components/ui'
import { isScannedPdfError } from './errors'

/** Parse failure: friendly guidance for scanned PDFs, the API's message otherwise. */
export function ParseError({ error, onPaste }: { error: unknown; onPaste?: () => void }) {
  if (isScannedPdfError(error)) {
    return (
      <div role="alert" className="flex gap-3 rounded-lg border border-fit-partial/30 bg-fit-partial-soft px-4 py-3 text-sm text-ink">
        <ScanText className="mt-0.5 size-5 shrink-0 text-fit-partial" aria-hidden />
        <div className="space-y-1.5">
          <p className="font-semibold">This PDF looks like a scan, so there is no text to read.</p>
          <ul className="list-disc space-y-0.5 pl-4 text-muted">
            <li>Export the resume from Word or Google Docs as a PDF or DOCX, then upload that.</li>
            <li>
              Or copy the text and{' '}
              {onPaste ? (
                <button type="button" onClick={onPaste} className="font-medium text-brand underline underline-offset-2">
                  paste it instead
                </button>
              ) : (
                'paste it instead'
              )}
              .
            </li>
          </ul>
        </div>
      </div>
    )
  }
  return <ErrorBox>{errorMessage(error)}</ErrorBox>
}
