import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { RouterProvider } from 'react-router'
import { ToastProvider } from './components/ui'
import { router } from './routes'
import { ProfileProvider } from './state/profile'
import './index.css'

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false, staleTime: 60_000, retry: 1 } },
})

async function start() {
  // `npm run dev:mock`: serve every API call from MSW fixtures, no backend needed.
  if (import.meta.env.VITE_MOCKS === 'true') {
    const { worker } = await import('./mocks/browser')
    await worker.start({ onUnhandledFrame: 'bypass', quiet: true })
  }
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <ProfileProvider>
          <ToastProvider>
            <RouterProvider router={router} />
          </ToastProvider>
        </ProfileProvider>
      </QueryClientProvider>
    </StrictMode>,
  )
}

void start()
