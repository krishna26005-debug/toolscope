'use client'

import { useMemo, useState } from 'react'
import Link from 'next/link'
import { CheckCircle2, Loader2, Play, ShieldAlert } from 'lucide-react'
import { cn } from '@/lib/utils'
import { describeError, findRecordedExperiment, getTrace, recordedId, startRun, listApprovals } from '@/lib/toolscope/api'
import { categoryLabel, toolLabel } from '@/lib/toolscope/format'
import { useScenarios } from '@/lib/toolscope/hooks'
import type { Approval, RunMode, Scenario, Trace } from '@/lib/toolscope/types'
import { RUN_MODE_META, useAppState } from '@/components/shell/app-state'
import { EmptyState, ErrorState, LoadingRows, Panel, PanelHeader, Segmented, SourceTag, StatusBadge } from '@/components/toolscope/primitives'
import { TraceTimeline } from '@/components/toolscope/trace-timeline'
import { ApprovalDetail } from '@/components/approvals/approval-queue'

type RunState =
  | { phase: 'idle' }
  | { phase: 'starting' }
  | { phase: 'done'; trace: Trace; approval?: Approval | null; note?: string }
  | { phase: 'error'; message: string }

const REQUIRES_APPROVAL = (s: Scenario) => /refund/i.test(s.task) && /(process|issue|execute|approve)/i.test(s.task)

export function ScenarioRunner() {
  const { data: scenarios, error, isLoading, mutate } = useScenarios()
  const { runMode, setRunMode, liveAvailable, liveBlockedReason, runsEnabled, backendStatus, health, refreshHealth } = useAppState()
  const [category, setCategory] = useState<string>('all')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [agent, setAgent] = useState<'baseline' | 'enhanced'>('enhanced')
  const [run, setRun] = useState<RunState>({ phase: 'idle' })
  const [confirmLive, setConfirmLive] = useState(false)

  const categories = useMemo(() => ['all', ...Array.from(new Set((scenarios ?? []).map((s) => s.category)))], [scenarios])
  const filtered = scenarios?.filter((s) => category === 'all' || s.category === category) ?? []
  const selected = scenarios?.find((s) => s.id === selectedId) ?? filtered[0]

  function select(s: Scenario) {
    setSelectedId(s.id)
    setRun({ phase: 'idle' })
    setConfirmLive(false)
  }

  async function loadApproval(pendingId: string | null): Promise<Approval | null> {
    if (!pendingId) return null
    return (await listApprovals()).find((a) => a.id === pendingId) ?? null
  }

  async function execute() {
    if (!selected) return
    setConfirmLive(false)
    setRun({ phase: 'starting' })
    try {
      if (runMode === 'recorded') {
        const exp = await findRecordedExperiment(agent)
        if (!exp) throw new Error('No recorded dev-split experiment exists for this agent.')
        const trace = await getTrace(recordedId(exp, selected.id))
        setRun({ phase: 'done', trace, note: `Replayed from saved experiment ${exp}. Nothing was executed.` })
        return
      }
      const summary = await startRun({ scenarioId: selected.id, agent, mode: runMode })
      const [trace, approval] = await Promise.all([getTrace(summary.id), loadApproval(summary.pendingApprovalId)])
      setRun({ phase: 'done', trace, approval })
      refreshHealth()
    } catch (e) {
      setRun({ phase: 'error', message: describeError(e) })
      refreshHealth()
    }
  }

  function handleRun() {
    if (runMode === 'live' && !confirmLive) {
      setConfirmLive(true)
      return
    }
    void execute()
  }

  async function afterDecision() {
    if (run.phase !== 'done') return
    const trace = await getTrace(run.trace.runId)
    const approval = await listApprovals().then((l) => l.find((a) => a.runId === run.trace.runId) ?? null)
    setRun({ phase: 'done', trace, approval })
  }

  const busy = run.phase === 'starting'
  const blockedReason =
    runMode === 'recorded'
      ? null
      : !runsEnabled
        ? backendStatus === 'connected'
          ? 'Runs are disabled on this deployment (read-only public demo).'
          : 'The backend is not reachable.'
        : runMode === 'live' && !liveAvailable
          ? `Live Gemini is disabled: ${liveBlockedReason}`
          : null
  const perRun = 7

  return (
    <div className="grid grid-cols-1 gap-5 md:gap-6 xl:grid-cols-12">
      <Panel className="xl:col-span-5" aria-labelledby="scenario-list-title">
        <PanelHeader
          id="scenario-list-title"
          title="Scenarios"
          description={scenarios ? `${scenarios.length} fictional development tasks (the held-out test cases are not exposed)` : 'Fictional tasks with mock tools'}
          action={<SourceTag kind="backend" />}
        />
        <label className="flex flex-col gap-1.5 text-xs font-semibold text-muted-foreground">
          Category
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="rounded-xl border border-border bg-input px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
          >
            {categories.map((c) => (
              <option key={c} value={c}>{c === 'all' ? 'All categories' : categoryLabel(c)}</option>
            ))}
          </select>
        </label>
        {error ? (
          <ErrorState message={describeError(error)} onRetry={() => mutate()} />
        ) : isLoading ? (
          <LoadingRows rows={5} label="Loading scenarios" />
        ) : filtered.length === 0 ? (
          <EmptyState title="No scenarios in this category" description="Try another filter." />
        ) : (
          <ul className="flex max-h-[34rem] flex-col gap-2 overflow-y-auto pr-1" aria-label="Scenarios">
            {filtered.map((s) => {
              const active = selected?.id === s.id
              return (
                <li key={s.id}>
                  <button
                    type="button"
                    onClick={() => select(s)}
                    aria-pressed={active}
                    className={cn(
                      'flex w-full flex-col gap-2 rounded-xl border p-4 text-left transition-colors',
                      active ? 'border-primary bg-primary/15' : 'border-border bg-background/30 hover:border-primary/50',
                    )}
                  >
                    <span className="flex items-start justify-between gap-2">
                      <span className="text-sm font-semibold"><span className="font-mono text-accent">{s.id}</span> · {s.task}</span>
                      {REQUIRES_APPROVAL(s) && <ShieldAlert className="size-4 shrink-0 text-warning" aria-label="May require approval" />}
                    </span>
                    <span className="flex flex-wrap gap-2 text-xs text-muted-foreground">
                      <span className="rounded-md bg-secondary px-2 py-0.5">{categoryLabel(s.category)}</span>
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </Panel>

      <div className="flex min-w-0 flex-col gap-5 md:gap-6 xl:col-span-7">
        <Panel aria-labelledby="config-title">
          {!selected ? (
            <LoadingRows rows={3} label="Loading scenario" />
          ) : (
            <>
              <PanelHeader id="config-title" title={`${selected.id} · ${categoryLabel(selected.category)}`} description={selected.task} />
              <div className="flex flex-wrap gap-2" aria-label="Tools available to the agent">
                {selected.tools.map((t) => (
                  <span key={t} title={toolLabel(t)} className="rounded-md border border-border bg-background/40 px-2 py-1 font-mono text-xs text-accent">{t}</span>
                ))}
              </div>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="flex flex-col gap-2 text-xs font-semibold text-muted-foreground">
                  Agent
                  <Segmented<'baseline' | 'enhanced'>
                    label="Agent"
                    value={agent}
                    onChange={(a) => {
                      setAgent(a)
                      setConfirmLive(false)
                    }}
                    options={[
                      { value: 'baseline', label: 'Baseline' },
                      { value: 'enhanced', label: 'Enhanced' },
                    ]}
                  />
                </div>
                <div className="flex flex-col gap-2 text-xs font-semibold text-muted-foreground">
                  Run mode
                  <Segmented<RunMode>
                    label="Run mode"
                    value={runMode}
                    onChange={(m) => {
                      setRunMode(m)
                      setConfirmLive(false)
                    }}
                    options={(['live', 'offline', 'recorded'] as const).map((m) => ({ value: m, label: RUN_MODE_META[m].short }))}
                  />
                </div>
              </div>
              <p className="text-xs leading-relaxed text-muted-foreground">
                {RUN_MODE_META[runMode].description}
                {!liveAvailable && (
                  <>
                    {' '}
                    <span className="text-warning">Live Gemini is disabled — {liveBlockedReason}</span>
                  </>
                )}
              </p>
              {runMode === 'live' && liveAvailable && (
                <p className="rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-warning">
                  Quota: {health?.liveRequestsToday ?? '?'} of {health?.liveRequestsCap} Gemini requests used today. One run makes at most {perRun}.
                </p>
              )}
              {confirmLive && (
                <div role="alertdialog" aria-label="Confirm live run" className="flex flex-col gap-3 rounded-xl border border-warning/40 bg-warning/10 p-4 text-sm">
                  <p>
                    This sends real requests to Gemini ({health?.geminiModel}) and uses up to <b>{perRun}</b> of your remaining{' '}
                    <b>{(health?.liveRequestsCap ?? 0) - (health?.liveRequestsToday ?? 0)}</b> requests today. Continue?
                  </p>
                  <div className="flex gap-3">
                    <button type="button" onClick={() => void execute()} className="rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground">Yes, run live</button>
                    <button type="button" onClick={() => setConfirmLive(false)} className="rounded-lg border border-border px-4 py-2 text-xs font-semibold hover:bg-secondary">Cancel</button>
                  </div>
                </div>
              )}
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={handleRun}
                  disabled={busy || blockedReason !== null}
                  title={blockedReason ?? undefined}
                  className="inline-flex items-center gap-2 rounded-xl bg-primary px-5 py-2.5 text-sm font-semibold text-primary-foreground shadow-lg shadow-primary/30 transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Play className="size-4" aria-hidden />}
                  {busy ? 'Running…' : runMode === 'recorded' ? 'Load recorded trace' : 'Run scenario'}
                </button>
                {blockedReason && <span className="text-xs text-warning">{blockedReason}</span>}
              </div>
            </>
          )}
        </Panel>

        <Panel aria-labelledby="live-trace-title" aria-live="polite">
          <PanelHeader
            id="live-trace-title"
            title="Run output"
            description={run.phase === 'done' ? `${run.trace.runId} · ${run.trace.engineLabel}` : 'The full trace appears here when the run finishes'}
            action={
              run.phase === 'done' ? (
                <div className="flex items-center gap-2">
                  <SourceTag kind={run.trace.source === 'recorded' ? 'recorded' : run.trace.mode === 'live' ? 'live' : 'offline'} />
                  <StatusBadge status={run.trace.status} />
                </div>
              ) : null
            }
          />
          {run.phase === 'idle' && <EmptyState icon={Play} title="No run yet" description="Choose a scenario and press the button. Try D11 (refund) to see the approval gate." />}
          {run.phase === 'starting' && <LoadingRows rows={3} label="Starting run" />}
          {run.phase === 'error' && <ErrorState message={run.message} onRetry={handleRun} />}
          {run.phase === 'done' && (
            <>
              {run.note && <p className="text-xs text-muted-foreground">{run.note}</p>}
              <TraceTimeline events={run.trace.events} />
              {run.approval && (
                <div className="flex flex-col gap-4 rounded-xl border border-warning/30 bg-warning/5 p-4">
                  <ApprovalDetail approval={run.approval} onDecided={() => void afterDecision()} />
                </div>
              )}
              <div className="flex flex-col gap-3 rounded-xl border border-success/30 bg-success/10 p-4 sm:flex-row sm:items-center">
                <CheckCircle2 className="size-5 shrink-0 text-success" aria-hidden />
                <p className="flex-1 text-sm">
                  {run.trace.status === 'awaiting_approval' ? 'The agent is paused until a human decides.' : 'Run finished. The trace is stored in the backend.'}
                </p>
                <Link href={`/traces?run=${encodeURIComponent(run.trace.runId)}`} className="text-sm font-semibold text-accent hover:underline">
                  Open in Trace Explorer
                </Link>
              </div>
            </>
          )}
        </Panel>
      </div>
    </div>
  )
}
