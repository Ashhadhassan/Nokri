import { useEffect } from 'react'
import { useSearchParams } from 'react-router'
import { BrowseJobs, RankedJobs } from '../features/jobs/Explorer'
import { rememberJobsSearch } from '../features/jobs/params'
import { useProfile } from '../state/profile'

/** Job explorer: ranked "Jobs for you" with a resume, plain search without one. */
export default function JobsPage() {
  const { hasProfile } = useProfile()
  const [sp] = useSearchParams()
  const search = sp.toString()
  useEffect(() => rememberJobsSearch(search), [search])
  return hasProfile ? <RankedJobs /> : <BrowseJobs />
}
