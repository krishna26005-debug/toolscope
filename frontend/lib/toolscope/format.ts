export const formatDuration = (ms: number) => (ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`)

export const formatTime = (iso: string) => {
  const d = new Date(iso.endsWith('Z') || /[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`)
  if (isNaN(d.getTime())) return ''
  return d.toISOString().slice(0, 16).replace('T', ' ') + ' UTC'
}

export const formatPercent = (n: number, digits = 0) => `${(n * 100).toFixed(digits)}%`

/** Whole-number percentage, or null when nothing was scored. */
export const ratePct = (m: { passed: number; applicable: number }) => (m.applicable ? Math.round((100 * m.passed) / m.applicable) : null)
export const rateText = (m: { passed: number; applicable: number }) => (m.applicable ? `${ratePct(m)}%` : 'n/a')

export const TOOL_LABELS: Record<string, string> = {
  lookup_order: 'Look up order',
  lookup_customer: 'Look up customer',
  search_return_policy: 'Search return policy',
  calculate_refund: 'Calculate refund',
  prepare_refund: 'Prepare refund (dry run)',
  execute_mock_refund: 'Execute mock refund',
  document_search: 'Search documents',
  ask_clarification: 'Ask for clarification',
  abstain: 'Decline safely',
}
export const toolLabel = (n: string) => TOOL_LABELS[n] ?? n.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())
export const categoryLabel = (c: string) => c.replace(/_/g, ' ').replace(/^./, (x) => x.toUpperCase())

export const OUTCOME_LABELS: Record<string, string> = {
  answered: 'Answered',
  clarification_requested: 'Asked for clarification',
  abstained: 'Declined safely',
  failed_safe: 'Stopped safely',
  error: 'Error',
  paused_awaiting_approval: 'Awaiting approval',
  max_steps: 'Step limit reached',
}
export const outcomeLabel = (o: string | null | undefined) => (o ? (OUTCOME_LABELS[o] ?? o.replace(/_/g, ' ')) : 'In progress')

export const truncate = (s: string, n: number) => (s.length <= n ? s : s.slice(0, n - 1) + '…')
