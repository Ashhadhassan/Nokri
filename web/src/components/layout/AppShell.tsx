import { NavLink, Outlet, useLocation } from 'react-router'
import { Bookmark, Briefcase, Lightbulb, Moon, Settings, Sun, UserRound } from 'lucide-react'
import { useEffect } from 'react'
import { useProfile } from '../../state/profile'
import { useTheme } from '../../state/settings'
import { useShortlistCount } from './shortlistCount'
import { cn } from '../../lib/cn'

const NAV = [
  { to: '/jobs', label: 'Jobs', icon: Briefcase },
  { to: '/insights', label: 'Insights', icon: Lightbulb },
  { to: '/shortlist', label: 'Shortlist', icon: Bookmark },
]

export function AppShell() {
  const [theme, toggleTheme] = useTheme()
  const { hasProfile } = useProfile()
  const shortlisted = useShortlistCount()
  const { pathname } = useLocation()
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])

  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-brand focus:px-4 focus:py-2 focus:text-brand-ink">
        Skip to content
      </a>
      <header className="sticky top-0 z-40 border-b border-line bg-surface/85 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-2 px-4 sm:px-6">
          <NavLink to="/" aria-label="Nokri home" className="mr-1 flex shrink-0 items-center gap-2 font-semibold tracking-tight sm:mr-6">
            <img src="/favicon.svg" alt="" className="size-7" />
            <span className="hidden sm:inline">Nokri</span>
          </NavLink>
          <nav aria-label="Main" className="flex items-center gap-1">
            {NAV.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) =>
                  cn(
                    'relative flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium transition sm:px-3',
                    isActive ? 'bg-brand-soft text-brand' : 'text-muted hover:bg-surface-2 hover:text-ink',
                  )
                }
              >
                <Icon className="size-4" aria-hidden />
                <span className="sr-only sm:not-sr-only">{label}</span>
                {to === '/shortlist' && shortlisted > 0 && (
                  <span className="rounded-full bg-brand px-1.5 text-[11px] font-semibold leading-4 text-brand-ink" aria-label={`${shortlisted} saved`}>
                    {shortlisted}
                  </span>
                )}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-1">
            <button type="button" onClick={toggleTheme} className="rounded-lg p-2 text-muted hover:bg-surface-2 hover:text-ink" aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}>
              {theme === 'dark' ? <Sun className="size-5" /> : <Moon className="size-5" />}
            </button>
            <NavLink to="/settings" className="rounded-lg p-2 text-muted hover:bg-surface-2 hover:text-ink" aria-label="Settings">
              <Settings className="size-5" />
            </NavLink>
            <NavLink
              to={hasProfile ? '/profile' : '/'}
              className="ml-1 flex items-center gap-1.5 rounded-lg border border-line px-3 py-1.5 text-sm font-medium hover:bg-surface-2"
            >
              <UserRound className="size-4" aria-hidden />
              <span className="sr-only sm:not-sr-only">{hasProfile ? 'Profile' : 'Add resume'}</span>
            </NavLink>
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 sm:py-8">
        <Outlet />
      </main>
      <footer className="border-t border-line py-5 text-center text-xs text-muted">
        Advisory tool, not a hiring decision. Your resume stays in this browser tab and is never stored on the server.
      </footer>
    </div>
  )
}
