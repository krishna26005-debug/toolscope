'use client'

import Link from 'next/link'
import { ChevronRight, ShieldCheck } from 'lucide-react'
import { useApprovals } from '@/lib/toolscope/hooks'
import { describeError } from '@/lib/toolscope/api'
import { formatTime } from '@/lib/toolscope/format'
import { ActionBadge, EmptyState, ErrorState, LoadingRows, Panel, PanelHeader, SourceTag } from '@/components/toolscope/primitives'

export function PendingApprovals() {
  const { data, error, isLoading, mutate } = useApprovals()
  const pending = data?.filter((a) => a.status === 'pending') ?? []

  return (
    <Panel aria-labelledby="pending-title">
      <PanelHeader
        id="pending-title"
        title="Pending approvals"
        description={data ? `${pending.length} mock action${pending.length === 1 ? '' : 's'} waiting for a human` : undefined}
        action={<SourceTag kind="backend" />}
      />
      {error ? (
        <ErrorState message={describeError(error)} onRetry={() => mutate()} />
      ) : isLoading ? (
        <LoadingRows rows={3} label="Loading approvals" />
      ) : pending.length === 0 ? (
        <EmptyState icon={ShieldCheck} title="Queue is clear" description="No agent is waiting on a human decision. Run scenario D11 to create one." />
      ) : (
        <ol className="flex flex-col">
          {pending.map((a, i) => (
            <li key={a.id} className="relative flex gap-3 pb-4 last:pb-0">
              {i < pending.length - 1 && <span className="absolute left-[7px] top-5 h-full w-px bg-border" aria-hidden />}
              <span className="relative mt-1.5 size-3.5 shrink-0 rounded-full border-2 border-accent bg-background" aria-hidden />
              <Link href={`/approvals?id=${a.id}`} className="group flex flex-1 items-center justify-between gap-3 rounded-lg transition-colors">
                <div className="flex min-w-0 flex-col gap-1">
                  <span className="text-sm font-semibold group-hover:text-accent">{a.action}</span>
                  <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <span className="font-mono">{a.tool}</span>
                    <span aria-hidden>·</span>
                    {formatTime(a.requestedAt)}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <ActionBadge />
                  <ChevronRight className="size-4 text-muted-foreground" aria-hidden />
                </div>
              </Link>
            </li>
          ))}
        </ol>
      )}
    </Panel>
  )
}
