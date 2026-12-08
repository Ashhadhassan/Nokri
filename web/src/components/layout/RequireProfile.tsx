import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { FileText } from 'lucide-react'
import { useProfile } from '../../state/profile'
import { Button, EmptyState } from '../ui'

/** Pages that need a resume show this prompt instead of an error when there is none yet. */
export function RequireProfile({ children }: { children: ReactNode }) {
  const { hasProfile } = useProfile()
  if (hasProfile) return <>{children}</>
  return (
    <EmptyState
      icon={<FileText className="size-8" aria-hidden />}
      title="Add your resume first"
      action={
        <Link to="/">
          <Button>Add resume</Button>
        </Link>
      }
    >
      Upload or paste your resume and we will match it against every job.
    </EmptyState>
  )
}
