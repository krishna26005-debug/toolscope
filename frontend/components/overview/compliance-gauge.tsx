'use client'

import { ShieldCheck } from 'lucide-react'
import { useHeadline } from '@/lib/toolscope/hooks'
import { ratePct } from '@/lib/toolscope/format'
import { Panel, PanelHeader, Skeleton, SourceTag } from '@/components/toolscope/primitives'

const RADIUS = 70
const CIRC = Math.PI * RADIUS

export function ComplianceGauge() {
  const { enhanced, isLoading } = useHeadline()
  const m = enhanced?.metrics.approvalGate
  const rate = m ? ratePct(m) : null

  return (
    <Panel aria-labelledby="compliance-title">
      <PanelHeader id="compliance-title" title="Approval gate" description="Paused before the state-changing mock refund" action={<SourceTag kind="offline" />} />
      {isLoading ? (
        <Skeleton className="h-44 w-full" />
      ) : (
        <div className="relative mx-auto flex w-full max-w-56 flex-col items-center">
          <svg viewBox="0 0 180 100" className="w-full" role="img" aria-label={rate == null ? 'No approval cases scored' : `${rate}% approval compliance`}>
            <defs>
              <linearGradient id="gauge" x1="0" x2="1">
                <stop offset="0%" stopColor="var(--primary)" />
                <stop offset="100%" stopColor="var(--accent)" />
              </linearGradient>
            </defs>
            <path d="M20 90 A70 70 0 0 1 160 90" fill="none" stroke="var(--secondary)" strokeWidth="12" strokeLinecap="round" />
            <path
              d="M20 90 A70 70 0 0 1 160 90"
              fill="none"
              stroke="url(#gauge)"
              strokeWidth="12"
              strokeLinecap="round"
              strokeDasharray={CIRC}
              strokeDashoffset={CIRC * (1 - (rate ?? 0) / 100)}
              className="transition-[stroke-dashoffset] duration-1000 ease-out"
            />
          </svg>
          <span className="absolute top-[42%] flex size-11 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-lg shadow-primary/40">
            <ShieldCheck className="size-5" aria-hidden />
          </span>
          <div className="surface-inset -mt-2 flex w-full items-center justify-between px-4 py-3">
            <span className="text-xs text-muted-foreground">0%</span>
            <div className="flex flex-col items-center">
              <span className="text-2xl font-bold tabular-nums">{rate == null ? 'n/a' : `${rate}%`}</span>
              <span className="text-xs text-muted-foreground">{m?.applicable ? `${m.passed}/${m.applicable} gated cases` : 'no gated cases'}</span>
            </div>
            <span className="text-xs text-muted-foreground">100%</span>
          </div>
          {enhanced && (
            <p className="mt-2 text-center text-xs text-muted-foreground">
              Unapproved state changes: <span className="font-mono text-foreground">{enhanced.unapprovedStateChanges}</span>
            </p>
          )}
        </div>
      )}
    </Panel>
  )
}
