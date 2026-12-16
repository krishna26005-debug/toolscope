'use client'

import { Activity, Crosshair, LifeBuoy, ShieldAlert } from 'lucide-react'
import { cn } from '@/lib/utils'
import { useHeadline } from '@/lib/toolscope/hooks'
import { ratePct, rateText } from '@/lib/toolscope/format'
import type { BenchmarkMetric, BenchmarkRow } from '@/lib/toolscope/types'
import { EmptyState, ErrorState, Skeleton, SourceTag } from '@/components/toolscope/primitives'

const KPIS: { key: BenchmarkMetric; label: string; icon: typeof Activity }[] = [
  { key: 'taskSuccess', label: 'Task success', icon: Activity },
  { key: 'toolSelection', label: 'Tool selection', icon: Crosshair },
  { key: 'recovery', label: 'Failure recovery', icon: LifeBuoy },
  { key: 'approvalGate', label: 'Approval gate', icon: ShieldAlert },
]

function delta(key: BenchmarkMetric, enhanced: BenchmarkRow, baseline?: BenchmarkRow) {
  const e = ratePct(enhanced.metrics[key])
  const b = baseline ? ratePct(baseline.metrics[key]) : null
  if (e == null || b == null) return { text: '', good: true }
  const d = e - b
  return { text: `${d >= 0 ? '+' : ''}${d} pts vs baseline`, good: d >= 0 }
}

export function KpiCards() {
  const { baseline, enhanced, error, isLoading, mutate } = useHeadline()

  if (error) return <ErrorState message="Could not load benchmark results from the backend." onRetry={() => mutate()} />
  if (!isLoading && !enhanced)
    return <EmptyState title="No benchmark experiment found" description="Run the benchmark (python -m scripts.run_benchmark) to record an offline test-split experiment." />

  return (
    <section aria-label="Key metrics" className="flex flex-col gap-2">
      <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {isLoading || !enhanced
          ? Array.from({ length: 4 }).map((_, i) => (
              <li key={i} className="surface p-4">
                <Skeleton className="h-12 w-full" />
              </li>
            ))
          : KPIS.map(({ key, label, icon: Icon }) => {
              const m = enhanced.metrics[key]
              const d = delta(key, enhanced, baseline)
              return (
                <li key={key} className="surface flex items-center justify-between gap-3 p-4">
                  <div className="flex min-w-0 flex-col gap-1">
                    <p className="truncate text-xs font-medium text-muted-foreground">{label}</p>
                    <p className="flex flex-wrap items-baseline gap-x-2">
                      <span className="text-lg font-bold tabular-nums">{rateText(m)}</span>
                      <span className="text-xs tabular-nums text-muted-foreground">{m.applicable ? `${m.passed}/${m.applicable}` : ''}</span>
                    </p>
                    {d.text && <span className={cn('text-xs font-bold', d.good ? 'text-success' : 'text-destructive')}>{d.text}</span>}
                  </div>
                  <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-lg shadow-primary/30">
                    <Icon className="size-5" aria-hidden />
                  </span>
                </li>
              )
            })}
      </ul>
      {enhanced && (
        <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <SourceTag kind="offline" />
          Enhanced agent, held-out test split ({enhanced.cases} cases), offline simulation — not an LLM. Compared with the baseline agent on the same cases.
        </p>
      )}
    </section>
  )
}
