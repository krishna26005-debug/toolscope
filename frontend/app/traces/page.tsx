import type { Metadata } from 'next'
import { TraceExplorer } from '@/components/traces/trace-explorer'

export const metadata: Metadata = { title: 'Trace Explorer' }

export default async function TracesPage({ searchParams }: { searchParams: Promise<{ run?: string }> }) {
  const { run } = await searchParams
  return <TraceExplorer initialRunId={run} />
}
