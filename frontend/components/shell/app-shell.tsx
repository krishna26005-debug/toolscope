'use client'

import { useEffect, useState } from 'react'
import { usePathname } from 'next/navigation'
import { X } from 'lucide-react'
import { AppStateProvider } from './app-state'
import { Sidebar } from './sidebar'
import { Topbar } from './topbar'

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const pathname = usePathname()

  useEffect(() => {
    if (!mobileOpen) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setMobileOpen(false)
    document.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = ''
    }
  }, [mobileOpen])

  if (pathname === '/login') return <>{children}</> // the sign-in page has no shell and loads no data

  return (
    <AppStateProvider>
      <div className="flex min-h-dvh gap-4 p-3 md:p-4">
        <aside className="surface sticky top-4 hidden h-[calc(100dvh-2rem)] w-64 shrink-0 lg:block">
          <Sidebar />
        </aside>

        {mobileOpen && (
          <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
            <button
              type="button"
              className="absolute inset-0 bg-background/70 backdrop-blur-sm"
              aria-label="Close navigation"
              onClick={() => setMobileOpen(false)}
            />
            <div className="absolute inset-y-0 left-0 w-72 animate-in slide-in-from-left bg-sidebar duration-200">
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                className="absolute right-3 top-4 z-10 flex size-8 items-center justify-center rounded-lg text-muted-foreground hover:text-foreground"
                aria-label="Close navigation"
              >
                <X className="size-4" aria-hidden />
              </button>
              <Sidebar onNavigate={() => setMobileOpen(false)} />
            </div>
          </div>
        )}

        <div className="flex min-w-0 flex-1 flex-col gap-5 md:gap-6 md:py-2 md:pr-2">
          <Topbar onMenu={() => setMobileOpen(true)} />
          <main key={pathname} className="flex animate-in fade-in flex-col gap-5 duration-300 md:gap-6">
            {children}
          </main>
          <footer className="pb-2 text-center text-xs text-muted-foreground">
            Benchmark figures are read from saved experiments in the backend. Customers, orders and refunds are fictional; no real action is ever taken.
          </footer>
        </div>
      </div>
    </AppStateProvider>
  )
}
