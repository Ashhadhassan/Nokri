import { PageHeader } from '../components/layout/PageHeader'
import { EmptyState } from '../components/ui'

/** Owned by v2 Track B. Placeholder from Phase 0. */
export default function LandingPage() {
  return (
    <>
      <PageHeader title="Landing" />
      <EmptyState title="Coming soon">Upload or paste a resume, pick a sample.</EmptyState>
    </>
  )
}
