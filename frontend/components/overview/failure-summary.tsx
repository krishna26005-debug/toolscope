'use client'

import Link from 'next/link'
import { useFailures } from '@/lib/toolscope/hooks'
import { describeError } from '@/lib/toolscope/api'
import { EmptyState, ErrorState, Panel, PanelHeader, Skeleton, SourceTag } from '@/components/toolscope/primitives'

export function FailureSummary() {
  const { data, error, isLoading, mutate } = useFailures()
  const types = (data?.types ?? []).filter((t) => t.baselineCount > 0 || t.enhancedCount > 0)
  const sorted = [...types].sort((a, b) => b.baselineCount - a.baselineCount)
  const total = sorted.reduce((s, t) => s + t.baselineCount, 0)

  return (
    <Panel aria-labelledby="failure-title">
      <PanelHeader
        id="failure-title"
        title="Failure summary"
        description={data?.available ? `Baseline failures by type (${data.split} split), with the enhanced agent's count alongside` : 'Failure types in the benchmark'}
        action={
          <div className="flex items-center gap-3">
            <SourceTag kind="offline" />
            <Link href="/failures" className="text-xs font-semibold text-accent hover:underline">View analysis</Link>
          </div>
        }
      />
      {error ? (
        <ErrorState message={describeError(error)} onRetry={() => mutate()} />
      ) : isLoading ? (
        <Skeleton className="h-24 w-full" />
      ) : !data?.available || sorted.length === 0 ? (
        <EmptyState title="No failure comparison yet" description="A baseline and an enhanced experiment on the same split are needed." />
      ) : (
        <>
          <div className="flex h-3 w-full overflow-hidden rounded-full" role="img" aria-label="Baseline failure share by type">
            {sorted.map((f, i) => (
              <span key={f.id} className="h-full" style={{ width: `${(100 * f.baselineCount) / Math.max(1, total)}%`, backgroundColor: `var(--chart-${(i % 5) + 1})` }} />
            ))}
          </div>
          <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {sorted.map((f, i) => (
              <li key={f.id} className="surface-inset flex flex-col gap-1 px-4 py-3">
                <span className="flex items-center gap-2 text-xs text-muted-foreground">
                  <span className="size-2 rounded-full" style={{ backgroundColor: `var(--chart-${(i % 5) + 1})` }} aria-hidden />
                  {f.label}
                </span>
                <span className="text-lg font-bold tabular-nums">
                  {f.baselineCount} <span className="text-xs font-medium text-muted-foreground">baseline → {f.enhancedCount} enhanced</span>
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Panel>
  )
}
