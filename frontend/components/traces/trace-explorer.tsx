'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import useSWR from 'swr'
import { ScrollText } from 'lucide-react'
import { cn } from '@/lib/utils'
import { describeError, listRecordedCases, recordedId } from '@/lib/toolscope/api'
import { categoryLabel, formatDuration, formatTime, outcomeLabel } from '@/lib/toolscope/format'
import { useExperiments, useRuns, useTrace } from '@/lib/toolscope/hooks'
import type { TraceEventType } from '@/lib/toolscope/types'
import { EmptyState, ErrorState, LoadingRows, ModeBadge, Panel, PanelHeader, Segmented, SourceTag, StatusBadge } from '@/components/toolscope/primitives'
import { TraceTimeline } from '@/components/toolscope/trace-timeline'

type Filter = 'all' | 'tools' | 'errors' | 'approvals'
const FILTERS: Record<Filter, TraceEventType[] | null> = {
  all: null,
  tools: ['tool_call', 'tool_result'],
  errors: ['error', 'retry'],
  approvals: ['approval_request', 'approval_decision', 'action'],
}
type Source = 'runs' | 'recorded'

export function TraceExplorer({ initialRunId }: { initialRunId?: string }) {
  const router = useRouter()
  const [source, setSource] = useState<Source>(initialRunId?.startsWith('rec:') ? 'recorded' : 'runs')
  const { data: runs, isLoading: runsLoading, error: runsError, mutate: reloadRuns } = useRuns()
  const { data: experiments } = useExperiments()
  const [expId, setExpId] = useState<string | null>(initialRunId?.startsWith('rec:') ? initialRunId.slice(4).split(':')[0] : null)
  const activeExp = expId ?? experiments?.find((e) => e.agent === 'enhanced' && e.split === 'dev' && e.engine === 'offline_sim')?.experiment_id ?? experiments?.[0]?.experiment_id ?? null
  const { data: cases, isLoading: casesLoading } = useSWR(source === 'recorded' && activeExp ? ['cases', activeExp] : null, () => listRecordedCases(activeExp!))

  const [runId, setRunId] = useState<string | null>(initialRunId ?? null)
  useEffect(() => {
    if (initialRunId) setRunId(initialRunId)
  }, [initialRunId])
  const activeId = runId ?? (source === 'runs' ? runs?.[0]?.id : null) ?? null
  const { data: trace, error, isLoading, mutate } = useTrace(activeId)
  const [filter, setFilter] = useState<Filter>('all')

  const pick = (id: string) => {
    setRunId(id)
    router.replace(`/traces?run=${encodeURIComponent(id)}`, { scroll: false })
  }
  const switchSource = (s: Source) => {
    setSource(s)
    setRunId(null)
    router.replace('/traces', { scroll: false })
  }

  const types = FILTERS[filter]
  const events = trace?.events.filter((e) => !types || types.includes(e.type)) ?? []
  const toolCalls = trace?.events.filter((e) => e.type === 'tool_call').length ?? 0
  const errors = trace?.events.filter((e) => e.status === 'error').length ?? 0
  const duration = trace?.events.at(-1)?.offsetMs ?? 0

  return (
    <div className="grid grid-cols-1 gap-5 md:gap-6 xl:grid-cols-12">
      <Panel className="xl:col-span-4" aria-labelledby="trace-runs-title">
        <PanelHeader id="trace-runs-title" title="Traces" action={<SourceTag kind={source === 'runs' ? 'backend' : 'recorded'} />} />
        <Segmented
          label="Trace source"
          value={source}
          onChange={switchSource}
          options={[
            { value: 'runs', label: 'My runs' },
            { value: 'recorded', label: 'Recorded benchmark' },
          ]}
        />
        {source === 'runs' ? (
          runsError ? (
            <ErrorState message={describeError(runsError)} onRetry={() => reloadRuns()} />
          ) : runsLoading || !runs ? (
            <LoadingRows rows={6} label="Loading runs" />
          ) : runs.length === 0 ? (
            <EmptyState title="No runs yet" description="Start one in the Scenario Runner, or switch to Recorded benchmark." />
          ) : (
            <ul className="flex max-h-[40rem] flex-col gap-2 overflow-y-auto pr-1">
              {runs.map((r) => (
                <li key={r.id}>
                  <button
                    type="button"
                    onClick={() => pick(r.id)}
                    aria-current={activeId === r.id ? 'true' : undefined}
                    className={cn(
                      'flex w-full flex-col gap-2 rounded-xl border p-3 text-left transition-colors',
                      activeId === r.id ? 'border-primary bg-primary/15' : 'border-border bg-background/30 hover:border-primary/50',
                    )}
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className="truncate text-sm font-semibold">{r.scenarioId ? `${r.scenarioId} · ` : ''}{r.title}</span>
                      <StatusBadge status={r.status} />
                    </span>
                    <span className="font-mono text-xs text-muted-foreground">{r.id} · {formatTime(r.startedAt)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )
        ) : (
          <>
            <label className="flex flex-col gap-1.5 text-xs font-semibold text-muted-foreground">
              Experiment
              <select
                value={activeExp ?? ''}
                onChange={(e) => {
                  setExpId(e.target.value)
                  setRunId(null)
                }}
                className="rounded-xl border border-border bg-input px-3 py-2 font-mono text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
              >
                {experiments?.map((e) => (
                  <option key={e.experiment_id} value={e.experiment_id}>
                    {e.experiment_id.slice(0, 12)} · {e.agent} · {e.split} · {e.engine === 'gemini' ? 'live Gemini' : 'offline sim'}
                  </option>
                ))}
              </select>
            </label>
            {casesLoading || !cases ? (
              <LoadingRows rows={6} label="Loading cases" />
            ) : (
              <ul className="flex max-h-[36rem] flex-col gap-2 overflow-y-auto pr-1">
                {cases.map((c) => {
                  const id = recordedId(activeExp!, c.caseId)
                  return (
                    <li key={c.caseId}>
                      <button
                        type="button"
                        disabled={!c.hasTrace}
                        onClick={() => pick(id)}
                        aria-current={activeId === id ? 'true' : undefined}
                        className={cn(
                          'flex w-full flex-col gap-1 rounded-xl border p-3 text-left transition-colors disabled:opacity-50',
                          activeId === id ? 'border-primary bg-primary/15' : 'border-border bg-background/30 hover:border-primary/50',
                        )}
                      >
                        <span className="text-sm font-semibold"><span className="font-mono text-accent">{c.caseId}</span> · {categoryLabel(c.category)}</span>
                        <span className="text-xs text-muted-foreground">{outcomeLabel(c.outcome)}{c.hasTrace ? '' : ' · no trace stored'}</span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </>
        )}
      </Panel>

      <Panel className="xl:col-span-8" aria-labelledby="trace-title">
        {!activeId ? (
          <EmptyState icon={ScrollText} title="Choose a trace" description="Pick a run or a recorded benchmark case on the left." />
        ) : error ? (
          <ErrorState message={describeError(error)} onRetry={() => mutate()} />
        ) : isLoading || !trace ? (
          <LoadingRows rows={6} label="Loading trace" />
        ) : (
          <>
            <PanelHeader
              id="trace-title"
              title={trace.title}
              description={<span className="font-mono">{trace.runId} · {trace.agent} · {trace.engineLabel}</span>}
              action={
                <div className="flex items-center gap-2">
                  {trace.source === 'recorded' ? <SourceTag kind="recorded" /> : <ModeBadge mode={trace.mode} />}
                  <StatusBadge status={trace.status} />
                </div>
              }
            />
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[
                ['Events', trace.events.length],
                ['Tool calls', toolCalls],
                ['Errors', errors],
                ['Duration', formatDuration(duration)],
              ].map(([k, v]) => (
                <div key={k} className="surface-inset px-4 py-3">
                  <dt className="text-xs text-muted-foreground">{k}</dt>
                  <dd className="text-lg font-bold tabular-nums">{v}</dd>
                </div>
              ))}
            </dl>
            <Segmented
              label="Filter events"
              value={filter}
              onChange={setFilter}
              options={[
                { value: 'all', label: 'All events' },
                { value: 'tools', label: 'Tool I/O' },
                { value: 'errors', label: 'Errors & retries' },
                { value: 'approvals', label: 'Approvals' },
              ]}
            />
            {events.length === 0 ? (
              <EmptyState title="No events match this filter" description="This run had no events of that type." />
            ) : (
              <TraceTimeline key={`${trace.runId}-${filter}`} events={events} defaultOpen={events[0]?.id} />
            )}
          </>
        )}
      </Panel>
    </div>
  )
}
