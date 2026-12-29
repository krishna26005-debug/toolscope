'use client'

import { useState } from 'react'
import { FlaskConical } from 'lucide-react'

export default function LoginPage() {
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const res = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password }) })
      if (res.ok) {
        window.location.href = '/'
        return
      }
      const j = await res.json().catch(() => null)
      setError(j?.error?.message ?? 'Sign-in failed.')
    } catch {
      setError('Could not reach the ToolScope web server.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-dvh items-center justify-center p-4">
      <form onSubmit={submit} className="surface flex w-full max-w-sm flex-col gap-4 p-6">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <FlaskConical className="size-4 text-primary" aria-hidden />
          ToolScope
        </div>
        <h1 className="text-lg font-bold">Sign in</h1>
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="text-muted-foreground">Dashboard password</span>
          <input
            type="password"
            autoComplete="current-password"
            autoFocus
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="rounded-lg border border-border bg-card/60 px-3 py-2 outline-none focus:ring-2 focus:ring-primary"
          />
        </label>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy}
          className="rounded-lg bg-primary px-3 py-2 text-sm font-semibold text-primary-foreground disabled:opacity-60"
        >
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
        <p className="text-xs text-muted-foreground">Customers, orders and refunds are fictional; no real action is ever taken.</p>
      </form>
    </div>
  )
}
