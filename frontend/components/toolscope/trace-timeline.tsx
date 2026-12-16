'use client'

import { useState } from 'react'
import {
  AlertTriangle,
  Brain,
  CheckCircle2,
  ChevronDown,
  CornerDownRight,
  Flag,
  Hand,
  MessageSquare,
  Play,
  Settings2,
  RotateCw,
  UserCheck,
  Wrench,
  type LucideIcon,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { formatDuration } from '@/lib/toolscope/format'
import type { TraceEvent, TraceEventType } from '@/lib/toolscope/types'

export const EVENT_META: Record<TraceEventType, { label: string; icon: LucideIcon }> = {
  task: { label: 'Task', icon: MessageSquare },
  action: { label: 'Mock action', icon: Play },
  system: { label: 'System', icon: Settings2 },
  reasoning: { label: 'Agent step', icon: Brain },
  tool_call: { label: 'Tool call', icon: Wrench },
  tool_result: { label: 'Tool result', icon: CornerDownRight },
  error: { label: 'Error', icon: AlertTriangle },
  retry: { label: 'Retry', icon: RotateCw },
  approval_request: { label: 'Approval request', icon: Hand },
  approval_decision: { label: 'Approval decision', icon: UserCheck },
  final: { label: 'Final', icon: Flag },
}

const STATUS_RING: Record<TraceEvent['status'], string> = {
  ok: 'bg-primary/15 text-accent border-primary/30',
  error: 'bg-destructive/15 text-destructive border-destructive/30',
  pending: 'bg-warning/15 text-warning border-warning/30',
  warning: 'bg-warning/15 text-warning border-warning/30',
}

export function TraceTimeline({ events, defaultOpen }: { events: TraceEvent[]; defaultOpen?: string }) {
  const [open, setOpen] = useState<Set<string>>(() => new Set(defaultOpen ? [defaultOpen] : []))
  const toggle = (id: string) =>
    setOpen((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  return (
    <ol className="flex flex-col">
      {events.map((e, i) => {
        const meta = EVENT_META[e.type]
        const Icon = meta.icon
        const expanded = open.has(e.id)
        const hasDetail = e.payload != null || Boolean(e.note)
        return (
          <li key={e.id} className="relative flex animate-in fade-in slide-in-from-bottom-1 gap-3 pb-3 duration-300 last:pb-0">
            {i < events.length - 1 && <span className="absolute left-[17px] top-10 h-[calc(100%-2.25rem)] w-px bg-border" aria-hidden />}
            <span className={cn('relative flex size-9 shrink-0 items-center justify-center rounded-xl border', STATUS_RING[e.status])}>
              <Icon className="size-4" aria-hidden />
            </span>
            <div className="surface-inset min-w-0 flex-1">
              <button
                type="button"
                onClick={() => hasDetail && toggle(e.id)}
                aria-expanded={hasDetail ? expanded : undefined}
                disabled={!hasDetail}
                className="flex w-full items-center gap-3 px-4 py-3 text-left disabled:cursor-default"
              >
                <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <span className="font-semibold uppercase tracking-wider">{meta.label}</span>
                    <span className="font-mono">+{formatDuration(e.offsetMs)}</span>
                    {e.latencyMs != null && <span className="font-mono">· {formatDuration(e.latencyMs)}</span>}
                    {e.badges.map((b) => (
                      <span key={b} className="rounded bg-secondary px-1.5 py-0.5 text-[10px] font-semibold normal-case tracking-normal text-secondary-foreground">{b}</span>
                    ))}
                  </span>
                  <span className={cn('truncate text-sm font-semibold', e.tool && e.type === 'tool_call' && 'font-mono')}>
                    {e.title}
                  </span>
                </div>
                {e.status === 'ok' && e.type === 'final' && <CheckCircle2 className="size-4 text-success" aria-label="Succeeded" />}
                {hasDetail && (
                  <ChevronDown className={cn('size-4 shrink-0 text-muted-foreground transition-transform', expanded && 'rotate-180')} aria-hidden />
                )}
              </button>
              {expanded && (
                <div className="flex flex-col gap-3 border-t border-border px-4 py-3">
                  {e.note && <p className="whitespace-pre-line text-sm leading-relaxed text-muted-foreground">{e.note}</p>}
                  {e.payload != null && (
                    <pre className="overflow-x-auto rounded-lg bg-background/80 p-3 font-mono text-xs leading-relaxed text-accent">
                      {JSON.stringify(e.payload, null, 2)}
                    </pre>
                  )}
                </div>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}
