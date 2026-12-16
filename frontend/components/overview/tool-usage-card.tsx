'use client'

import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useHeadline } from '@/lib/toolscope/hooks'
import { toolLabel } from '@/lib/toolscope/format'
import { ChartTooltip, EmptyState, Panel, PanelHeader, Skeleton, SourceTag } from '@/components/toolscope/primitives'

export function ToolUsageCard() {
  const { enhanced, isLoading } = useHeadline()
  const data = (enhanced?.toolOutcomes ?? [])
    .map((t) => ({ tool: t.tool, calls: t.completed + t.failed, failed: t.failed }))
    .sort((a, b) => b.calls - a.calls)
  const total = data.reduce((s, t) => s + t.calls, 0)
  const max = Math.max(1, ...data.map((t) => t.calls))

  return (
    <Panel aria-labelledby="usage-title">
      <PanelHeader
        id="usage-title"
        title="Calls by tool"
        description={enhanced ? `${total} mock tool calls across ${enhanced.cases} held-out cases (enhanced agent)` : undefined}
        action={<SourceTag kind="offline" />}
      />
      {isLoading ? (
        <Skeleton className="h-52 w-full" />
      ) : data.length === 0 ? (
        <EmptyState title="No tool calls recorded" description="No test-split experiment has been recorded." />
      ) : (
        <>
          <div className="surface-inset h-44 w-full bg-gradient-to-b from-primary/20 to-transparent p-3">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.map((d) => ({ ...d, name: toolLabel(d.tool) }))} margin={{ top: 8, right: 4, left: -22, bottom: 0 }}>
                <XAxis dataKey="name" hide />
                <YAxis tickLine={false} axisLine={false} tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }} allowDecimals={false} />
                <Tooltip content={<ChartTooltip unit=" calls" />} cursor={{ fill: 'var(--foreground)', fillOpacity: 0.05 }} />
                <Bar dataKey="calls" name="Calls" fill="var(--foreground)" radius={[6, 6, 6, 6]} barSize={10} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <ul className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
            {data.map((t) => (
              <li key={t.tool} className="flex flex-col gap-1.5">
                <span className="truncate font-mono text-xs text-muted-foreground" title={t.tool}>{t.tool}</span>
                <span className="text-sm font-bold tabular-nums">
                  {t.calls}
                  {t.failed > 0 && <span className="ml-1 text-xs font-medium text-destructive">{t.failed} failed</span>}
                </span>
                <span className="h-1 rounded-full bg-secondary">
                  <span className="block h-full rounded-full bg-primary" style={{ width: `${(t.calls / max) * 100}%` }} />
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Panel>
  )
}
