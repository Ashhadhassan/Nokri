import { PageHeader } from '../components/layout/PageHeader'
import { InsightsView } from '../features/insights/InsightsView'

export default function InsightsPage() {
  return (
    <>
      <PageHeader title="Insights" subtitle="What to learn next, and what it would do for your matches." />
      <InsightsView />
    </>
  )
}
