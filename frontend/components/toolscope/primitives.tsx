import { AlertCircle, Inbox, RotateCw } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { DataSource, RunMode, RunStatus } from '@/lib/toolscope/types'

export function Panel({
  className,
  children,
  as: Tag = 'section',
  ...props
}: React.HTMLAttributes<HTMLElement> & { as?: 'section' | 'div' | 'article' }) {
  return (
    <Tag className={cn('surface flex flex-col gap-4 p-5 md:p-6', className)} {...props}>
      {children}
    </Tag>
  )
}

export function PanelHeader({
  title,
  description,
  action,
  id,
}: {
  title: string
  description?: React.ReactNode
  action?: React.ReactNode
  id?: string
}) {
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="flex flex-col gap-1">
        <h2 id={id} className="text-base font-bold text-balance">
          {title}
        </h2>
        {description && <p className="text-sm text-muted-foreground text-pretty">{description}</p>}
      </div>
      {action}
    </div>
  )
}

const SOURCE_META: Record<DataSource, { label: string; title: string; className: string }> = {
  recorded: { label: 'Recorded', title: 'Saved benchmark experiment from the backend (reports/experiments)', className: 'border-accent/30 bg-accent/10 text-accent' },
  offline: { label: 'Offline sim', title: 'Deterministic scripted simulation, not an LLM', className: 'border-warning/30 bg-warning/10 text-warning' },
  live: { label: 'Live Gemini', title: 'Real Gemini API call made by the backend', className: 'border-success/30 bg-success/10 text-success' },
  backend: { label: 'Backend', title: 'Read live from this backend database', className: 'border-primary/40 bg-primary/10 text-primary-foreground' },
  static: { label: 'Reference', title: 'Static description, not measured data', className: 'border-border bg-secondary text-muted-foreground' },
}

/** Says where a panel's numbers come from, so nothing recorded or simulated looks like a live measurement. */
export function SourceTag({ kind, className }: { kind: DataSource; className?: string }) {
  const m = SOURCE_META[kind]
  return (
    <span
      title={m.title}
      className={cn('inline-flex shrink-0 items-center rounded-md border px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wider', m.className, className)}
    >
      {m.label}
    </span>
  )
}

const STATUS_STYLES: Record<RunStatus, { label: string; className: string }> = {
  completed: { label: 'Completed', className: 'bg-success/15 text-success border-success/25' },
  stopped: { label: 'Stopped safely', className: 'bg-accent/15 text-accent border-accent/25' },
  failed: { label: 'Failed', className: 'bg-destructive/15 text-destructive border-destructive/25' },
  awaiting_approval: { label: 'Awaiting approval', className: 'bg-warning/15 text-warning border-warning/25' },
  running: { label: 'Running', className: 'bg-accent/15 text-accent border-accent/25' },
}

export function StatusBadge({ status }: { status: RunStatus }) {
  const s = STATUS_STYLES[status]
  return (
    <span className={cn('inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold', s.className)}>
      <span className="size-1.5 rounded-full bg-current" aria-hidden />
      {s.label}
    </span>
  )
}

const MODE_LABEL: Record<RunMode, string> = { live: 'Live Gemini', offline: 'Offline sim', recorded: 'Recorded' }

export function ModeBadge({ mode }: { mode: RunMode }) {
  return (
    <span className="inline-flex items-center whitespace-nowrap rounded-md bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground">
      {MODE_LABEL[mode]}
    </span>
  )
}

export function ActionBadge() {
  return (
    <span className="inline-flex items-center whitespace-nowrap rounded-full border border-warning/25 bg-warning/15 px-2.5 py-0.5 text-xs font-semibold text-warning">
      State-changing · mock
    </span>
  )
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('animate-pulse rounded-lg bg-foreground/[0.06]', className)} aria-hidden />
}

export function LoadingRows({ rows = 4, label = 'Loading' }: { rows?: number; label?: string }) {
  return (
    <div role="status" className="flex flex-col gap-3">
      <span className="sr-only">{label}…</span>
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-14 w-full" />
      ))}
    </div>
  )
}

export function EmptyState({
  title,
  description,
  icon: Icon = Inbox,
  action,
}: {
  title: string
  description: string
  icon?: React.ComponentType<{ className?: string }>
  action?: React.ReactNode
}) {
  return (
    <div className="surface-inset flex flex-col items-center gap-3 px-6 py-10 text-center">
      <span className="flex size-11 items-center justify-center rounded-xl bg-secondary text-accent">
        <Icon className="size-5" />
      </span>
      <div className="flex flex-col gap-1">
        <p className="text-sm font-semibold">{title}</p>
        <p className="max-w-sm text-sm text-muted-foreground text-pretty">{description}</p>
      </div>
      {action}
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-xl border border-destructive/30 bg-destructive/10 p-4 sm:flex-row sm:items-center">
      <AlertCircle className="size-5 shrink-0 text-destructive" aria-hidden />
      <p className="flex-1 text-sm text-foreground">{message}</p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-semibold hover:bg-secondary"
        >
          <RotateCw className="size-3.5" aria-hidden />
          Retry
        </button>
      )}
    </div>
  )
}

export function Segmented<T extends string>({
  value,
  onChange,
  options,
  label,
}: {
  value: T
  onChange: (v: T) => void
  options: { value: T; label: string }[]
  label: string
}) {
  return (
    <div role="tablist" aria-label={label} className="flex flex-wrap items-center gap-1 rounded-xl border border-border bg-background/40 p-1">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="tab"
          aria-selected={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            'rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors',
            value === o.value ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function ChartTooltip({
  active,
  payload,
  label,
  unit = '',
}: {
  active?: boolean
  payload?: { name?: string; value?: number | string; color?: string; dataKey?: string }[]
  label?: string | number
  unit?: string
}) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-xl border border-border bg-popover/95 px-3 py-2 text-xs shadow-xl backdrop-blur">
      {label !== undefined && <p className="mb-1 font-semibold text-foreground">{label}</p>}
      <ul className="flex flex-col gap-1">
        {payload.map((p) => (
          <li key={String(p.dataKey ?? p.name)} className="flex items-center gap-2 text-muted-foreground">
            <span className="size-2 rounded-full" style={{ backgroundColor: p.color }} aria-hidden />
            <span>{p.name}</span>
            <span className="ml-auto pl-3 font-mono font-semibold text-foreground">
              {p.value}
              {unit}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}
