/** Render a component with the app's providers and an in-memory router. */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { ToastProvider } from '../components/ui'
import { ProfileProvider } from '../state/profile'

export function renderWithApp(ui: ReactElement, { route = '/', path = '*' }: { route?: string; path?: string } = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  const router = createMemoryRouter([{ path, element: ui }], { initialEntries: [route] })
  return render(
    <QueryClientProvider client={qc}>
      <ProfileProvider>
        <ToastProvider>
          <RouterProvider router={router} />
        </ToastProvider>
      </ProfileProvider>
    </QueryClientProvider>,
  )
}

/** Put a parsed resume into the profile store before rendering. */
export function seedProfile(skills = ['Python', 'Docker', 'SQL'], years = 6) {
  sessionStorage.setItem(
    'nokri.profile.v1',
    JSON.stringify({ resumeText: 'Backend engineer with Python, Docker and SQL.', parsedSkills: skills, skills, parsedYears: years, experienceYears: years }),
  )
}
