/**
 * All routes, fixed in Phase 0 so parallel tracks never edit this file.
 * Each page file is owned by one track (see docs/V2_PLAN.md §4).
 */
import { lazy, Suspense, type ReactNode } from 'react'
import { createBrowserRouter } from 'react-router'
import { AppShell } from './components/layout/AppShell'
import { RequireProfile } from './components/layout/RequireProfile'
import { Skeleton } from './components/ui'

const Landing = lazy(() => import('./pages/Landing'))
const Profile = lazy(() => import('./pages/Profile'))
const Match = lazy(() => import('./pages/Match'))
const Jobs = lazy(() => import('./pages/Jobs'))
const JobDetail = lazy(() => import('./pages/JobDetail'))
const Shortlist = lazy(() => import('./pages/Shortlist'))
const Compare = lazy(() => import('./pages/Compare'))
const Insights = lazy(() => import('./pages/Insights'))
const Admin = lazy(() => import('./pages/Admin'))
const Settings = lazy(() => import('./pages/Settings'))
const NotFound = lazy(() => import('./pages/NotFound'))

function PageFallback() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading">
      <Skeleton className="h-9 w-64" />
      <Skeleton className="h-40 w-full" />
      <Skeleton className="h-40 w-full" />
    </div>
  )
}

const page = (el: ReactNode, needsProfile = false) => (
  <Suspense fallback={<PageFallback />}>{needsProfile ? <RequireProfile>{el}</RequireProfile> : el}</Suspense>
)

export const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { path: '/', element: page(<Landing />) },
      { path: '/profile', element: page(<Profile />, true) },
      { path: '/match', element: page(<Match />, true) },
      { path: '/jobs', element: page(<Jobs />) },
      { path: '/jobs/:jobId', element: page(<JobDetail />) },
      { path: '/shortlist', element: page(<Shortlist />) },
      { path: '/compare', element: page(<Compare />) },
      { path: '/insights', element: page(<Insights />, true) },
      { path: '/admin', element: page(<Admin />) },
      { path: '/settings', element: page(<Settings />) },
      { path: '*', element: page(<NotFound />) },
    ],
  },
])
