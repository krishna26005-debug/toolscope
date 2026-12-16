'use client'

import Image from 'next/image'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { ScanSearch } from 'lucide-react'
import { cn } from '@/lib/utils'
import { NAV_SECTIONS } from './nav-items'
import { useAppState } from './app-state'

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname()
  const { backendStatus, health, liveAvailable } = useAppState()

  return (
    <div className="flex h-full flex-col gap-6 p-4">
      <Link href="/" onClick={onNavigate} className="flex items-center gap-3 px-2 pt-2">
        <span className="flex size-9 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-lg shadow-primary/30">
          <ScanSearch className="size-5" aria-hidden />
        </span>
        <span className="flex flex-col leading-tight">
          <span className="text-sm font-bold tracking-[0.18em]">TOOLSCOPE</span>
          <span className="text-xs text-muted-foreground">Agent evaluation</span>
        </span>
      </Link>

      <div className="h-px bg-gradient-to-r from-transparent via-border to-transparent" aria-hidden />

      <nav aria-label="Primary" className="flex flex-1 flex-col gap-6 overflow-y-auto">
        {NAV_SECTIONS.map((section) => (
          <div key={section.title} className="flex flex-col gap-1">
            <p className="px-3 pb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              {section.title}
            </p>
            {section.items.map((item) => {
              const active = item.href === '/' ? pathname === '/' : pathname.startsWith(item.href)
              const Icon = item.icon
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={onNavigate}
                  aria-current={active ? 'page' : undefined}
                  className={cn(
                    'group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors',
                    active
                      ? 'bg-sidebar-accent text-foreground shadow-inner'
                      : 'text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground',
                  )}
                >
                  <span
                    className={cn(
                      'flex size-8 items-center justify-center rounded-lg transition-colors',
                      active ? 'bg-primary text-primary-foreground' : 'bg-sidebar-accent text-accent group-hover:text-foreground',
                    )}
                  >
                    <Icon className="size-4" aria-hidden />
                  </span>
                  {item.label}
                </Link>
              )
            })}
          </div>
        ))}
      </nav>

      <div className="relative overflow-hidden rounded-2xl border border-border">
        <Image
          src="/images/sidebar-wave.png"
          alt=""
          fill
          sizes="240px"
          className="object-cover opacity-80"
        />
        <div className="relative flex flex-col gap-3 bg-gradient-to-t from-background/90 via-background/50 to-transparent p-4 pt-12">
          <div>
            <p className="text-sm font-semibold">
              {backendStatus === 'connected' ? 'Backend connected' : backendStatus === 'checking' ? 'Checking backend…' : 'Backend not running'}
            </p>
            <p className="text-xs leading-relaxed text-muted-foreground">
              {backendStatus !== 'connected'
                ? 'Start the API on port 8000, then reload.'
                : health?.publicDemo
                  ? 'Read-only demo: runs and approvals are disabled.'
                  : liveAvailable
                    ? 'Live Gemini is enabled. Runs use your quota.'
                    : 'Offline simulation is available. Live Gemini is off.'}
            </p>
          </div>
          <Link
            href="/methodology"
            onClick={onNavigate}
            className="rounded-lg bg-foreground/10 px-3 py-2 text-center text-xs font-semibold uppercase tracking-wider text-foreground backdrop-blur transition-colors hover:bg-foreground/20"
          >
            How it is measured
          </Link>
        </div>
      </div>
    </div>
  )
}
