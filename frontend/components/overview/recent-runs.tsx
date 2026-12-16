'use client'

import Link from 'next/link'
import { Play } from 'lucide-react'
import { useRuns } from '@/lib/toolscope/hooks'
import { describeError } from '@/lib/toolscope/api'
import { formatTime } from '@/lib/toolscope/format'
import { EmptyState, ErrorState, LoadingRows, ModeBadge, Panel, PanelHeader, SourceTag, StatusBadge } from '@/components/toolscope/primitives'

export function RecentRuns() {
  const { data, error, isLoading, mutate } = useRuns()
  const shown = data?.slice(0, 6)

  return (
    <Panel aria-labelledby="runs-title">
      <PanelHeader
        id="runs-title"
        title="Recent runs"
        description={data ? `${data.length} run${data.length === 1 ? '' : 's'} stored in this backend` : undefined}
        action={<SourceTag kind="backend" />}
      />
      {error ? (
        <ErrorState message={describeError(error)} onRetry={() => mutate()} />
      ) : isLoading || !shown ? (
        <LoadingRows rows={5} label="Loading runs" />
      ) : shown.length === 0 ? (
        <EmptyState
          icon={Play}
          title="No runs yet"
          description="Runs you start in the Scenario Runner appear here."
          action={<Link href="/scenarios" className="text-sm font-semibold text-accent hover:underline">Open Scenario Runner</Link>}
        />
      ) : (
        <div className="-mx-2 overflow-x-auto">
          <table className="w-full min-w-[480px] text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs uppercase tracking-wider text-muted-foreground">
                <th scope="col" className="px-2 pb-3 font-semibold">Run</th>
                <th scope="col" className="px-2 pb-3 font-semibold">Engine</th>
                <th scope="col" className="px-2 pb-3 font-semibold">Agent</th>
                <th scope="col" className="px-2 pb-3 font-semibold">Tool calls</th>
                <th scope="col" className="px-2 pb-3 font-semibold">Status</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((run) => (
                <tr key={run.id} className="border-b border-border/60 last:border-0">
                  <td className="px-2 py-3">
                    <Link href={`/traces?run=${encodeURIComponent(run.id)}`} className="flex flex-col gap-0.5 hover:text-accent">
                      <span className="max-w-[15rem] truncate font-semibold">{run.scenarioId ? `${run.scenarioId} · ` : ''}{run.title}</span>
                      <span className="font-mono text-xs text-muted-foreground">{run.id} · {formatTime(run.startedAt)}</span>
                    </Link>
                  </td>
                  <td className="px-2 py-3"><ModeBadge mode={run.mode} /></td>
                  <td className="px-2 py-3 capitalize">{run.agent}</td>
                  <td className="px-2 py-3 font-mono text-xs text-muted-foreground">{run.toolCalls ?? '—'}</td>
                  <td className="px-2 py-3"><StatusBadge status={run.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  )
}
