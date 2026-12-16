'use client'

import { useState } from 'react'
import Link from 'next/link'
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import { cn } from '@/lib/utils'
import { useFailures } from '@/lib/toolscope/hooks'
import { describeError, recordedId } from '@/lib/toolscope/api'
import { categoryLabel } from '@/lib/toolscope/format'
import { ChartTooltip, EmptyState, ErrorState, LoadingRows, Panel, PanelHeader, Segmented, Skeleton, SourceTag } from '@/components/toolscope/primitives'

const color = (i: number) => `var(--chart-${(i % 5) + 1})`
type Who = 'baseline' | 'enhanced'

export function FailureAnalysis() {
  const { data, error, isLoading, mutate } = useFailures()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [who, setWho] = useState<Who>('baseline')

  if (error) return <ErrorState message={describeError(error)} onRetry={() => mutate()} />
  if (!isLoading && !data?.available)
    return <EmptyState title="No comparison available" description="Both a baseline and an enhanced experiment on the same split are needed. Run the offline benchmark first." />

  const count = (t: { baselineCount: number; enhancedCount: number }) => (who === 'baseline' ? t.baselineCount : t.enhancedCount)
  const types = data?.types ?? []
  const sorted = [...types].sort((a, b) => count(b) - count(a))
  const selected = sorted.find((f) => f.id === selectedId) ?? sorted[0]
  const total = sorted.reduce((s, f) => s + count(f), 0)
  const failing = selected?.cases.filter((c) => (who === 'baseline' ? c.baselineFailed : c.enhancedFailed)) ?? []

  return (
    <>
      <p role="note" className="rounded-xl border border-warning/30 bg-warning/10 px-4 py-3 text-sm">
        <span className="font-semibold text-warning">Offline simulation.</span> {data?.split} split · benchmark {data?.version}. These patterns come from the scripted
        simulator, not from a language model.
      </p>
      <div className="grid grid-cols-1 gap-5 md:gap-6 xl:grid-cols-12">
        <Panel className="xl:col-span-5" aria-labelledby="fail-dist-title">
          <PanelHeader id="fail-dist-title" title="Failure distribution" description={`${total} failed case${total === 1 ? '' : 's'} counted by type (${who})`} action={<SourceTag kind="offline" />} />
          <Segmented<Who>
            label="Agent"
            value={who}
            onChange={setWho}
            options={[
              { value: 'baseline', label: 'Baseline' },
              { value: 'enhanced', label: 'Enhanced' },
            ]}
          />
          <div className="relative h-56">
            {isLoading ? (
              <Skeleton className="size-full" />
            ) : total === 0 ? (
              <div className="flex size-full items-center justify-center text-sm text-muted-foreground">No failures recorded for this agent.</div>
            ) : (
              <>
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={sorted.map((f) => ({ ...f, count: count(f) }))}
                      dataKey="count"
                      nameKey="label"
                      innerRadius="62%"
                      outerRadius="90%"
                      paddingAngle={3}
                      stroke="none"
                      onClick={(_, i) => setSelectedId(sorted[i].id)}
                      className="cursor-pointer"
                    >
                      {sorted.map((f) => (
                        <Cell key={f.id} fill={color(types.indexOf(f))} opacity={selected?.id === f.id ? 1 : 0.45} />
                      ))}
                    </Pie>
                    <Tooltip content={<ChartTooltip unit=" cases" />} />
                  </PieChart>
                </ResponsiveContainer>
                <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                  <span className="text-3xl font-bold tabular-nums">{selected ? count(selected) : 0}</span>
                  <span className="max-w-28 text-center text-xs text-muted-foreground">{selected?.label}</span>
                </div>
              </>
            )}
          </div>
          {isLoading ? (
            <LoadingRows rows={5} />
          ) : (
            <ul className="flex flex-col gap-1" aria-label="Failure types">
              {sorted.map((f) => (
                <li key={f.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedId(f.id)}
                    aria-pressed={selected?.id === f.id}
                    className={cn('flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm transition-colors', selected?.id === f.id ? 'bg-primary/15' : 'hover:bg-secondary/60')}
                  >
                    <span className="size-2.5 shrink-0 rounded-full" style={{ backgroundColor: color(types.indexOf(f)) }} aria-hidden />
                    <span className="flex-1">{f.label}</span>
                    <span className="text-xs text-muted-foreground">{f.baselineCount} → {f.enhancedCount}</span>
                    <span className="w-6 text-right font-bold tabular-nums">{count(f)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <p className="text-xs text-muted-foreground">“a → b”: failed cases for baseline → enhanced.</p>
        </Panel>

        <Panel className="xl:col-span-7" aria-labelledby="fail-detail-title" aria-live="polite">
          {!selected ? (
            <LoadingRows rows={4} />
          ) : (
            <>
              <PanelHeader
                id="fail-detail-title"
                title={selected.label}
                description={`Categories: ${selected.categories.map(categoryLabel).join(', ')}`}
                action={<SourceTag kind="offline" />}
              />
              <p className="text-sm leading-relaxed text-pretty"><b>Expected behaviour:</b> {selected.expected}</p>
              <p className="text-sm leading-relaxed text-muted-foreground text-pretty"><b>Limitation:</b> {selected.limitation}</p>
              <div className="flex flex-col gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Cases that failed ({who})</h3>
                {failing.length === 0 ? (
                  <p className="surface-inset p-4 text-sm text-muted-foreground">No failing cases of this type for the {who} agent.</p>
                ) : (
                  <ul className="flex flex-col gap-2">
                    {failing.map((c) => (
                      <li key={c.id} className="surface-inset flex flex-col gap-1 p-4">
                        <span className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-sm font-semibold text-accent">{c.id}</span>
                          {data?.[`${who}Experiment` as const] && (
                            <Link
                              className="ml-auto text-xs font-semibold text-accent hover:underline"
                              href={`/traces?run=${encodeURIComponent(recordedId(data[`${who}Experiment` as const]!, c.id))}`}
                            >
                              Open recorded trace
                            </Link>
                          )}
                        </span>
                        {c.reasons.filter((r) => r.toLowerCase().startsWith(who)).map((r, i) => (
                          <span key={i} className="font-mono text-xs leading-relaxed text-muted-foreground">• {r}</span>
                        ))}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </>
          )}
        </Panel>
      </div>
    </>
  )
}
