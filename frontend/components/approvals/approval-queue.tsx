'use client'

import { useState } from 'react'
import Link from 'next/link'
import { Check, CheckCircle2, Clock, Loader2, ShieldCheck, X, XCircle } from 'lucide-react'
import { cn } from '@/lib/utils'
import { decideApproval, describeError } from '@/lib/toolscope/api'
import { formatTime } from '@/lib/toolscope/format'
import { useApprovals } from '@/lib/toolscope/hooks'
import type { Approval } from '@/lib/toolscope/types'
import { useAppState } from '@/components/shell/app-state'
import { ActionBadge, EmptyState, ErrorState, LoadingRows, Panel, PanelHeader, Segmented, SourceTag } from '@/components/toolscope/primitives'

type Tab = 'pending' | 'decided'

export function ApprovalQueue({ initialId }: { initialId?: string }) {
  const { data, error, isLoading, mutate } = useApprovals()
  const [tab, setTab] = useState<Tab>('pending')
  const [selectedId, setSelectedId] = useState<string | null>(initialId ?? null)

  const list = data?.filter((a) => (tab === 'pending' ? a.status === 'pending' : a.status !== 'pending')) ?? []
  const selected = data?.find((a) => a.id === selectedId) ?? list[0]

  return (
    <div className="grid grid-cols-1 gap-5 md:gap-6 xl:grid-cols-12">
      <Panel className="xl:col-span-5" aria-labelledby="queue-title">
        <PanelHeader id="queue-title" title="Queue" description="Agents paused before a state-changing mock action" action={<SourceTag kind="backend" />} />
        <Segmented
          label="Approval status"
          value={tab}
          onChange={(t) => {
            setTab(t)
            setSelectedId(null)
          }}
          options={[
            { value: 'pending', label: `Pending${data ? ` (${data.filter((a) => a.status === 'pending').length})` : ''}` },
            { value: 'decided', label: `Decided${data ? ` (${data.filter((a) => a.status !== 'pending').length})` : ''}` },
          ]}
        />
        {error ? (
          <ErrorState message={describeError(error)} onRetry={() => mutate()} />
        ) : isLoading ? (
          <LoadingRows rows={4} label="Loading approvals" />
        ) : list.length === 0 ? (
          <EmptyState
            icon={ShieldCheck}
            title={tab === 'pending' ? 'Queue is clear' : 'No decisions yet'}
            description={tab === 'pending' ? 'Run scenario D11 (refund) in the Scenario Runner to create a request.' : 'Approve or reject a pending request to see it here.'}
          />
        ) : (
          <ul className="flex flex-col gap-2">
            {list.map((a) => (
              <li key={a.id}>
                <button
                  type="button"
                  onClick={() => setSelectedId(a.id)}
                  aria-pressed={selected?.id === a.id}
                  className={cn(
                    'flex w-full flex-col gap-2 rounded-xl border p-4 text-left transition-colors',
                    selected?.id === a.id ? 'border-primary bg-primary/15' : 'border-border bg-background/30 hover:border-primary/50',
                  )}
                >
                  <span className="flex items-start justify-between gap-2">
                    <span className="text-sm font-semibold">{a.action}</span>
                    {a.status === 'pending' ? <ActionBadge /> : <DecisionBadge status={a.status} />}
                  </span>
                  <span className="font-mono text-xs text-muted-foreground">
                    {a.id} · {formatTime(a.requestedAt)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <Panel className="xl:col-span-7" aria-labelledby="detail-title" aria-live="polite">
        {!selected ? (
          <EmptyState title="Select a request" description="Choose an approval to inspect the exact action and its arguments." />
        ) : (
          <ApprovalDetail approval={selected} onDecided={() => mutate()} />
        )}
      </Panel>
    </div>
  )
}

function DecisionBadge({ status }: { status: Approval['status'] }) {
  const approved = status === 'approved'
  const expired = status === 'expired'
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold',
        approved ? 'border-success/25 bg-success/15 text-success' : expired ? 'border-border bg-secondary text-muted-foreground' : 'border-destructive/25 bg-destructive/15 text-destructive',
      )}
    >
      {approved ? <Check className="size-3" aria-hidden /> : expired ? <Clock className="size-3" aria-hidden /> : <X className="size-3" aria-hidden />}
      {approved ? 'Approved' : expired ? 'Expired' : 'Rejected'}
    </span>
  )
}

/** Shows one approval and, when it is pending, the Approve / Reject controls. The backend re-validates every decision. */
export function ApprovalDetail({ approval: a, onDecided }: { approval: Approval; onDecided: () => void }) {
  const { runsEnabled, health } = useAppState()
  const [busy, setBusy] = useState<'approve' | 'reject' | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function decide(d: 'approve' | 'reject') {
    setBusy(d)
    setError(null)
    try {
      await decideApproval(a, d)
      onDecided()
    } catch (e) {
      setError(describeError(e))
      onDecided() // the state may have changed (already decided / expired); refresh it
    } finally {
      setBusy(null)
    }
  }

  const disabledReason = !runsEnabled ? (health?.publicDemo ? 'Read-only public demo: decisions are disabled.' : 'The backend is not reachable.') : null

  return (
    <>
      <PanelHeader
        id="detail-title"
        title={a.action}
        description={
          <>
            {a.title} · <span className="font-mono capitalize">{a.agent}</span>
          </>
        }
        action={<ActionBadge />}
      />
      <div className="flex flex-col gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Proposed call (bound to this exact hash)</h3>
        <pre className="surface-inset overflow-x-auto p-4 font-mono text-xs leading-relaxed text-accent">{`${a.tool}(${JSON.stringify(a.args, null, 2)})`}</pre>
        <p className="break-all font-mono text-[11px] text-muted-foreground">action_hash {a.actionHash}</p>
      </div>
      {a.task && (
        <div className="flex flex-col gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Task being handled</h3>
          <p className="surface-inset p-4 text-sm leading-relaxed">{a.task}</p>
        </div>
      )}
      <p className="text-xs leading-relaxed text-muted-foreground">
        Requested {formatTime(a.requestedAt)} · expires {formatTime(a.expiresAt)} in{' '}
        <Link href={`/traces?run=${encodeURIComponent(a.runId)}`} className="font-mono text-accent hover:underline">
          {a.runId}
        </Link>
        . {a.mockNotice}
      </p>
      {error && <ErrorState message={error} />}
      {a.status === 'pending' ? (
        <>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={() => decide('approve')}
              disabled={busy !== null || disabledReason !== null}
              className="inline-flex items-center gap-2 rounded-xl bg-primary px-5 py-2.5 text-sm font-semibold text-primary-foreground shadow-lg shadow-primary/30 hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy === 'approve' ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Check className="size-4" aria-hidden />}
              Approve mock refund
            </button>
            <button
              type="button"
              onClick={() => decide('reject')}
              disabled={busy !== null || disabledReason !== null}
              className="inline-flex items-center gap-2 rounded-xl border border-border px-5 py-2.5 text-sm font-semibold hover:bg-secondary disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy === 'reject' ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <X className="size-4" aria-hidden />}
              Reject
            </button>
          </div>
          {disabledReason && <p className="text-xs text-warning">{disabledReason}</p>}
        </>
      ) : (
        <div
          role="status"
          className={cn(
            'flex items-center gap-3 rounded-xl border p-4 text-sm',
            a.status === 'approved' ? 'border-success/30 bg-success/10' : 'border-border bg-secondary/40',
          )}
        >
          {a.status === 'approved' ? <CheckCircle2 className="size-5 text-success" aria-hidden /> : <XCircle className="size-5 text-muted-foreground" aria-hidden />}
          {a.status === 'approved'
            ? `Approved${a.decidedBy ? ` by ${a.decidedBy}` : ''} · state ${a.rawState}. Only a mock ledger entry was written.`
            : a.status === 'rejected'
              ? 'Rejected. The refund was not executed.'
              : 'Expired. This request can no longer be approved.'}
        </div>
      )}
    </>
  )
}
