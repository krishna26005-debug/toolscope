'use client'

import { useEffect, useRef, useState } from 'react'
import { usePathname } from 'next/navigation'
import { FlaskConical, Menu, RefreshCw, Server } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { RunMode } from '@/lib/toolscope/types'
import { RUN_MODE_META, useAppState } from './app-state'
import { ALL_NAV_ITEMS } from './nav-items'

export function Topbar({ onMenu }: { onMenu: () => void }) {
  const pathname = usePathname()
  const current =
    ALL_NAV_ITEMS.find((i) => (i.href === '/' ? pathname === '/' : pathname.startsWith(i.href))) ?? ALL_NAV_ITEMS[0]

  return (
    <header className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onMenu}
          className="flex size-10 items-center justify-center rounded-xl border border-border bg-card/60 text-foreground lg:hidden"
          aria-label="Open navigation"
        >
          <Menu className="size-5" aria-hidden />
        </button>
        <div className="min-w-0">
          <p className="text-xs text-muted-foreground">
            ToolScope <span aria-hidden>/</span> <span className="text-foreground">{current.label}</span>
          </p>
          <h1 className="truncate text-lg font-bold text-balance md:text-xl">{current.label}</h1>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <FictionBadge />
        <RunModeSwitch />
        <ConnectionStatus />
        <SignOut />
      </div>
    </header>
  )
}

function FictionBadge() {
  const { health } = useAppState()
  return (
    <span
      title="Customers, orders and refunds are fictional. Refunds are written to a local mock ledger only."
      className="inline-flex items-center gap-1.5 rounded-full border border-warning/30 bg-warning/10 px-3 py-1.5 text-xs font-semibold text-warning"
    >
      <FlaskConical className="size-3.5" aria-hidden />
      {health?.publicDemo ? 'Read-only demo · fictional data' : 'Fictional data · mock actions'}
    </span>
  )
}

function RunModeSwitch() {
  const { runMode, setRunMode, liveAvailable, liveBlockedReason } = useAppState()
  const modes: RunMode[] = ['live', 'offline', 'recorded']

  return (
    <div role="radiogroup" aria-label="Run mode" className="flex items-center gap-1 rounded-full border border-border bg-card/60 p-1">
      {modes.map((mode) => {
        const disabled = mode === 'live' && !liveAvailable
        const selected = runMode === mode
        return (
          <button
            key={mode}
            type="button"
            role="radio"
            aria-checked={selected}
            aria-disabled={disabled}
            title={disabled ? `Live Gemini is disabled: ${liveBlockedReason}` : RUN_MODE_META[mode].description}
            onClick={() => !disabled && setRunMode(mode)}
            className={cn(
              'flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold transition-colors',
              selected ? 'bg-primary text-primary-foreground shadow-md shadow-primary/30' : 'text-muted-foreground hover:text-foreground',
              disabled && 'cursor-not-allowed opacity-40 hover:text-muted-foreground',
            )}
          >
            {mode === 'live' && (
              <span
                className={cn('size-1.5 rounded-full', selected ? 'bg-primary-foreground' : 'bg-accent')}
                aria-hidden
              />
            )}
            {RUN_MODE_META[mode].short}
            {disabled && <span className="sr-only"> (disabled: {liveBlockedReason})</span>}
          </button>
        )
      })}
    </div>
  )
}

function ConnectionStatus() {
  const { backendStatus, health, refreshHealth } = useAppState()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const label =
    backendStatus === 'checking' ? 'Checking…' : backendStatus === 'connected' ? 'Backend connected' : 'Backend unavailable'
  const geminiText = !health?.geminiConfigured ? 'No key configured' : health.liveEnabled ? 'Enabled' : 'Configured · live runs off'

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="dialog"
        className="flex items-center gap-2 rounded-full border border-border bg-card/60 px-3 py-1.5 text-xs font-semibold transition-colors hover:bg-card"
      >
        <span className="relative flex size-2">
          {backendStatus === 'connected' && (
            <span className="absolute inline-flex size-full animate-ping rounded-full bg-success opacity-60" aria-hidden />
          )}
          <span
            className={cn(
              'relative inline-flex size-2 rounded-full',
              backendStatus === 'connected' && 'bg-success',
              backendStatus === 'unavailable' && 'bg-destructive',
              backendStatus === 'checking' && 'bg-muted-foreground',
            )}
            aria-hidden
          />
        </span>
        {label}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Backend connection details"
          className="absolute right-0 z-50 mt-2 w-80 max-w-[calc(100vw-2rem)] rounded-2xl border border-border bg-popover p-4 shadow-2xl shadow-background"
        >
          <div className="flex items-center gap-2">
            <Server className="size-4 text-accent" aria-hidden />
            <p className="text-sm font-semibold">FastAPI backend</p>
          </div>
          <dl className="mt-3 grid grid-cols-2 gap-y-2 text-xs">
            <dt className="text-muted-foreground">Status</dt>
            <dd className="text-right font-medium">{label}</dd>
            <dt className="text-muted-foreground">Round trip</dt>
            <dd className="text-right font-mono">{health?.latencyMs != null ? `${health.latencyMs} ms` : '—'}</dd>
            <dt className="text-muted-foreground">Mode</dt>
            <dd className="text-right font-medium">{health?.message ?? '—'}</dd>
            <dt className="text-muted-foreground">Runs &amp; approvals</dt>
            <dd className="text-right font-medium">{health?.runsEnabled ? 'Enabled' : 'Disabled'}</dd>
            <dt className="text-muted-foreground">Gemini</dt>
            <dd className="text-right font-medium">{geminiText}</dd>
            <dt className="text-muted-foreground">Gemini model</dt>
            <dd className="text-right font-mono">{health?.geminiModel ?? '—'}</dd>
            <dt className="text-muted-foreground">Requests today</dt>
            <dd className="text-right font-mono">
              {health?.liveRequestsToday != null ? `${health.liveRequestsToday} / ${health.liveRequestsCap}` : '—'}
            </dd>
          </dl>
          {health?.liveDisabledReason && <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{health.liveDisabledReason}</p>}
          <p className="mt-2 text-xs leading-relaxed text-muted-foreground">The Gemini key never leaves the backend; this page cannot read it.</p>

          <button
            type="button"
            onClick={refreshHealth}
            className="mt-3 flex w-full items-center justify-center gap-2 rounded-lg border border-border px-3 py-2 text-xs font-semibold hover:bg-secondary"
          >
            <RefreshCw className="size-3.5" aria-hidden />
            Re-check connection
          </button>
        </div>
      )}
    </div>
  )
}

function SignOut() {
  const [required, setRequired] = useState(false)
  useEffect(() => {
    fetch('/api/auth/session', { cache: 'no-store' })
      .then((r) => r.json())
      .then((j) => setRequired(!!j.authRequired && !!j.authenticated))
      .catch(() => {})
  }, [])
  if (!required) return null
  return (
    <button
      type="button"
      onClick={async () => {
        await fetch('/api/auth/logout', { method: 'POST' })
        window.location.href = '/login'
      }}
      className="rounded-full border border-border bg-card/60 px-3 py-1.5 text-xs font-semibold text-muted-foreground hover:text-foreground"
    >
      Sign out
    </button>
  )
}
