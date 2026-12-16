'use client'

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useHeadline } from '@/lib/toolscope/hooks'
import { categoryLabel } from '@/lib/toolscope/format'
import { ChartTooltip, EmptyState, Panel, PanelHeader, Skeleton, SourceTag } from '@/components/toolscope/primitives'

/** Task success per benchmark category, baseline vs enhanced, from the saved test-split experiments. */
export function ActivityChart() {
  const { baseline, enhanced, isLoading } = useHeadline()
  const cats = enhanced?.byCategory ?? []
  const data = cats.map((c) => {
    const b = baseline?.byCategory.find((x) => x.category === c.category)
    return {
      category: categoryLabel(c.category),
      Baseline: b && b.cases ? Math.round((100 * b.passed) / b.cases) : 0,
      Enhanced: c.cases ? Math.round((100 * c.passed) / c.cases) : 0,
    }
  })
  const h = Math.max(240, data.length * 30 + 40)

  return (
    <Panel aria-labelledby="activity-title">
      <PanelHeader
        id="activity-title"
        title="Task success by category"
        description="Share of cases passed in each failure category, held-out test split"
        action={<SourceTag kind="offline" />}
      />
      <div className="flex items-center gap-4 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span className="size-2 rounded-full bg-warning" aria-hidden /> Baseline
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2 rounded-full bg-accent" aria-hidden /> Enhanced
        </span>
      </div>
      <div className="w-full" style={{ height: h }}>
        {isLoading ? (
          <Skeleton className="size-full" />
        ) : data.length === 0 ? (
          <EmptyState title="No category data" description="No test-split experiment has been recorded." />
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} layout="vertical" margin={{ top: 4, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="var(--border)" strokeDasharray="4 6" horizontal={false} />
              <XAxis type="number" domain={[0, 100]} unit="%" tickLine={false} axisLine={false} tick={{ fill: 'var(--muted-foreground)', fontSize: 12 }} />
              <YAxis type="category" dataKey="category" width={130} tickLine={false} axisLine={false} tick={{ fill: 'var(--muted-foreground)', fontSize: 12 }} />
              <Tooltip content={<ChartTooltip unit="%" />} cursor={{ fill: 'var(--foreground)', fillOpacity: 0.05 }} />
              <Bar dataKey="Baseline" fill="var(--warning)" radius={[0, 6, 6, 0]} barSize={7} />
              <Bar dataKey="Enhanced" fill="var(--accent)" radius={[0, 6, 6, 0]} barSize={7} />
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </Panel>
  )
}
