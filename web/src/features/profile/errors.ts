import { ApiError } from '../../api/client'

/** True for the API's "scanned PDF / no selectable text" rejection. */
export function isScannedPdfError(e: unknown): boolean {
  return e instanceof ApiError && e.status === 422 && /selectable text|scanned/i.test(e.message)
}
