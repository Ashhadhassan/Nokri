import { PageHeader } from '../components/layout/PageHeader'
import { EmptyState } from '../components/ui'

/** Owned by v2 Track C. Placeholder from Phase 0. */
export default function JobsPage() {
  return (
    <>
      <PageHeader title="Jobs" />
      <EmptyState title="Coming soon">Filters, sort, ranked job cards.</EmptyState>
    </>
  )
}
