'use client'

import { useState } from 'react'
import Link from 'next/link'
import { ArrowUpRight } from 'lucide-react'
import { useHeadline } from '@/lib/toolscope/hooks'
import { ratePct, rateText } from '@/lib/toolscope/format'
import { EmptyState, Panel, PanelHeader, Segmented, Skeleton, SourceTag } from '@/components/toolscope/primitives'

const R = 52
const C = 2 * Math.PI * R

export function BenchmarkCard() {
  const { baseline, enhanced, isLoading } = useHeadline()
  const rows = [baseline, enhanced].filter((r): r is NonNullable<typeof r> => Boolean(r))
  const [which, setWhich] = useState<'baseline' | 'enhanced'>('enhanced')
  const row = rows.find((r) => r.agent === which) ?? rows[0]
  const overall = row ? (ratePct(row.metrics.taskSuccess) ?? 0) : 0

  return (
    <Panel aria-labelledby="bench-title">
      <PanelHeader
        id="bench-title"
        title="Benchmark comparison"
        description="Held-out test split"
        action={
          <Link
            href="/benchmarks"
            className="flex size-8 items-center justify-center rounded-lg bg-secondary text-muted-foreground hover:text-foreground"
            aria-label="Open benchmark results"
          >
            <ArrowUpRight className="size-4" aria-hidden />
          </Link>
        }
      />
      {isLoading ? (
        <Skeleton className="h-44 w-full" />
      ) : !row ? (
        <EmptyState title="No test-split experiment" description="Run the offline benchmark to record one." />
      ) : (
        <>
          <Segmented
            label="Agent"
            value={which}
            onChange={setWhich}
            options={[
              { value: 'baseline', label: 'Baseline' },
              { value: 'enhanced', label: 'Enhanced' },
            ]}
          />
          <div className="flex items-center gap-4">
            <dl className="flex flex-1 flex-col gap-3">
              <div className="surface-inset px-4 py-3">
                <dt className="text-xs text-muted-foreground">Tool selection</dt>
                <dd className="text-lg font-bold tabular-nums">{rateText(row.metrics.toolSelection)}</dd>
              </div>
              <div className="surface-inset px-4 py-3">
                <dt className="text-xs text-muted-foreground">Failure recovery</dt>
                <dd className="text-lg font-bold tabular-nums">{rateText(row.metrics.recovery)}</dd>
              </div>
            </dl>
            <div className="relative flex size-36 shrink-0 items-center justify-center">
              <svg viewBox="0 0 120 120" className="absolute inset-0 -rotate-90" aria-hidden>
                <defs>
                  <linearGradient id="ring" x1="0" x2="1" y1="0" y2="1">
                    <stop offset="0%" stopColor="var(--accent)" />
                    <stop offset="100%" stopColor="var(--primary)" />
                  </linearGradient>
                </defs>
                <circle cx="60" cy="60" r={R} fill="none" stroke="var(--secondary)" strokeWidth="9" />
                <circle
                  cx="60" cy="60" r={R} fill="none" stroke="url(#ring)" strokeWidth="9" strokeLinecap="round"
                  strokeDasharray={C} strokeDashoffset={C * (1 - overall / 100)}
                  className="transition-[stroke-dashoffset] duration-700 ease-out"
                />
              </svg>
              <div className="flex flex-col items-center">
                <span className="text-xs text-muted-foreground">Task success</span>
                <span className="text-3xl font-bold tabular-nums">{overall}%</span>
                <span className="text-xs tabular-nums text-muted-foreground">{row.metrics.taskSuccess.passed}/{row.metrics.taskSuccess.applicable}</span>
              </div>
            </div>
          </div>
          <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <SourceTag kind="offline" /> {row.cases} cases · {row.engineLabel.toLowerCase()}
          </p>
        </>
      )}
    </Panel>
  )
}
