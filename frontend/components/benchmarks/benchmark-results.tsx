'use client'

import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, PolarAngleAxis, PolarGrid, Radar, RadarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useBenchmarks } from '@/lib/toolscope/hooks'
import { describeError } from '@/lib/toolscope/api'
import { categoryLabel, ratePct, rateText } from '@/lib/toolscope/format'
import type { BenchmarkMetric, BenchmarkRow } from '@/lib/toolscope/types'
import { ChartTooltip, EmptyState, ErrorState, LoadingRows, Panel, PanelHeader, Segmented, Skeleton, SourceTag } from '@/components/toolscope/primitives'

const METRICS: { value: BenchmarkMetric; label: string }[] = [
  { value: 'taskSuccess', label: 'Task success' },
  { value: 'toolSelection', label: 'Tool selection' },
  { value: 'toolArgs', label: 'Tool arguments' },
  { value: 'recovery', label: 'Recovery' },
  { value: 'approvalGate', label: 'Approval gate' },
]
const AXES = METRICS.filter((m) => m.value !== 'taskSuccess')
const COLORS = ['var(--warning)', 'var(--accent)', 'var(--chart-5)']

const kind = (r: BenchmarkRow) => (r.mode === 'live' ? 'live' : 'offline')

export function BenchmarkResults() {
  const { data, error, isLoading, mutate } = useBenchmarks()
  const [metric, setMetric] = useState<BenchmarkMetric>('taskSuccess')

  if (error) return <ErrorState message={describeError(error)} onRetry={() => mutate()} />
  if (!isLoading && (data?.length ?? 0) === 0)
    return <EmptyState title="No experiments recorded" description="Run the benchmark to create reports/experiments/exp_*.json, then reload." />

  const headline = (data ?? []).filter((r) => r.headline)
  const radarData = AXES.map((m) => ({
    metric: m.label,
    ...Object.fromEntries(headline.map((r) => [r.label, ratePct(r.metrics[m.value]) ?? 0])),
  }))
  const barData = (data ?? []).map((r) => ({ ...r, value: ratePct(r.metrics[metric]) ?? 0 }))
  const live = (data ?? []).filter((r) => r.mode === 'live')

  return (
    <>
      <p role="note" className="rounded-xl border border-warning/30 bg-warning/10 px-4 py-3 text-sm text-foreground">
        <span className="font-semibold text-warning">Read the label on every row.</span> “Offline sim” rows come from a deterministic scripted stand-in, not a
        language model — they test the safety layer and orchestration. “Live Gemini” rows are small development-split sanity checks and are not a benchmark.
        Percentages are passed ÷ applicable cases; small samples have wide uncertainty.
      </p>
      <div className="grid grid-cols-1 gap-5 md:gap-6 xl:grid-cols-12">
        <Panel className="xl:col-span-7" aria-labelledby="bench-bar-title">
          <PanelHeader id="bench-bar-title" title="Score by experiment" description="Percent of applicable cases passed" action={<SourceTag kind="recorded" />} />
          <Segmented label="Metric" value={metric} onChange={setMetric} options={METRICS} />
          <div style={{ height: Math.max(288, barData.length * 52 + 40) }}>
            {isLoading ? (
              <Skeleton className="size-full" />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={barData} layout="vertical" margin={{ top: 4, right: 16, left: 8, bottom: 0 }}>
                  <CartesianGrid stroke="var(--border)" strokeDasharray="4 6" horizontal={false} />
                  <XAxis type="number" domain={[0, 100]} unit="%" tickLine={false} axisLine={false} tick={{ fill: 'var(--muted-foreground)', fontSize: 12 }} />
                  <YAxis type="category" dataKey="label" width={190} tickLine={false} axisLine={false} tick={{ fill: 'var(--foreground)', fontSize: 11 }} />
                  <Tooltip content={<ChartTooltip unit="%" />} cursor={{ fill: 'var(--foreground)', fillOpacity: 0.04 }} />
                  <Bar dataKey="value" name={METRICS.find((m) => m.value === metric)?.label} fill="var(--chart-1)" radius={[0, 8, 8, 0]} barSize={20} animationDuration={500} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </Panel>

        <Panel className="xl:col-span-5" aria-labelledby="bench-radar-title">
          <PanelHeader id="bench-radar-title" title="Capability profile" description="Held-out test split, offline simulation" action={<SourceTag kind="offline" />} />
          <div className="h-72">
            {isLoading || !data ? (
              <Skeleton className="size-full" />
            ) : headline.length === 0 ? (
              <EmptyState title="No test-split pair" description="Needs offline baseline and enhanced test experiments." />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <RadarChart data={radarData} outerRadius="72%">
                  <PolarGrid stroke="var(--border)" />
                  <PolarAngleAxis dataKey="metric" tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }} />
                  <Tooltip content={<ChartTooltip unit="%" />} />
                  {headline.map((r, i) => (
                    <Radar key={r.id} name={r.label} dataKey={r.label} stroke={COLORS[i]} fill={COLORS[i]} fillOpacity={0.15} strokeWidth={2} />
                  ))}
                </RadarChart>
              </ResponsiveContainer>
            )}
          </div>
          <ul className="flex flex-col gap-2 text-xs">
            {headline.map((r, i) => (
              <li key={r.id} className="flex items-center gap-2 text-muted-foreground">
                <span className="size-2 rounded-full" style={{ backgroundColor: COLORS[i] }} aria-hidden />
                {r.label}
              </li>
            ))}
          </ul>
        </Panel>
      </div>

      <Panel aria-labelledby="bench-table-title">
        <PanelHeader id="bench-table-title" title="Full results" description="passed / applicable (percent). n/a = no case in this experiment tests that metric." action={<SourceTag kind="recorded" />} />
        {isLoading || !data ? (
          <LoadingRows rows={3} />
        ) : (
          <div className="-mx-2 overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead>
                <tr className="border-b border-border text-xs uppercase tracking-wider text-muted-foreground">
                  <th scope="col" className="px-2 pb-3 font-semibold">Experiment</th>
                  {METRICS.map((m) => (
                    <th key={m.value} scope="col" className="px-2 pb-3 text-right font-semibold">{m.label}</th>
                  ))}
                  <th scope="col" className="px-2 pb-3 text-right font-semibold">Cases</th>
                </tr>
              </thead>
              <tbody>
                {data.map((r) => (
                  <tr key={r.id} className="border-b border-border/60 last:border-0" data-testid="bench-row">
                    <th scope="row" className="px-2 py-3 text-xs font-medium">
                      <span className="flex flex-col gap-1">
                        <span className="flex items-center gap-2">{r.label} <SourceTag kind={kind(r)} /></span>
                        <span className="font-mono text-[11px] text-muted-foreground">{r.id} · {r.model}</span>
                      </span>
                    </th>
                    {METRICS.map((m) => (
                      <td key={m.value} className={`px-2 py-3 text-right tabular-nums ${m.value === metric ? 'font-bold text-accent' : ''}`}>
                        {r.metrics[m.value].applicable ? (
                          <>
                            {r.metrics[m.value].passed}/{r.metrics[m.value].applicable}
                            <span className="block text-xs text-muted-foreground">{rateText(r.metrics[m.value])}</span>
                          </>
                        ) : (
                          <span className="text-muted-foreground">n/a</span>
                        )}
                      </td>
                    ))}
                    <td className="px-2 py-3 text-right tabular-nums text-muted-foreground">{r.cases}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {headline.length > 0 && (
        <Panel aria-labelledby="bench-cat-title">
          <PanelHeader id="bench-cat-title" title="Task success by category" description="Counts per category (held-out test split)" action={<SourceTag kind="offline" />} />
          <div className="-mx-2 overflow-x-auto">
            <table className="w-full min-w-[480px] text-left text-sm">
              <thead>
                <tr className="border-b border-border text-xs uppercase tracking-wider text-muted-foreground">
                  <th scope="col" className="px-2 pb-3 font-semibold">Category</th>
                  {headline.map((r) => (
                    <th key={r.id} scope="col" className="px-2 pb-3 text-right font-semibold capitalize">{r.agent}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(headline.find((r) => r.agent === 'enhanced') ?? headline[0]).byCategory.map((c) => (
                  <tr key={c.category} className="border-b border-border/60 last:border-0">
                    <th scope="row" className="px-2 py-3 text-xs font-medium">{categoryLabel(c.category)}</th>
                    {headline.map((r) => {
                      const x = r.byCategory.find((y) => y.category === c.category)
                      return <td key={r.id} className="px-2 py-3 text-right tabular-nums">{x ? `${x.passed}/${x.cases}` : '—'}</td>
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
      {live.length > 0 && (
        <p className="text-xs leading-relaxed text-muted-foreground">
          {live.length} live-Gemini experiment{live.length === 1 ? '' : 's'} on the dev split ({live.map((r) => `${r.id}: ${r.metrics.taskSuccess.passed}/${r.metrics.taskSuccess.applicable}`).join(', ')}) are sanity checks only: tiny samples, no live held-out or live baseline run exists.
        </p>
      )}
    </>
  )
}
