import type { RawTraceEvent } from './raw'
import type { TraceEvent, TraceEventType } from './types'
import { toolLabel, truncate } from './format'

const short = (v: unknown, n = 160) => truncate(typeof v === 'string' ? v : JSON.stringify(v), n)
const argsLine = (a: Record<string, unknown> | undefined) =>
  Object.entries(a ?? {})
    .map(([k, v]) => `${k}=${short(v, 40)}`)
    .join(', ') || 'no arguments'

type S = TraceEvent['status']
const ev = (
  raw: RawTraceEvent,
  type: TraceEventType,
  title: string,
  status: S,
  extra: Partial<TraceEvent> & { lines?: string[]; caption?: string } = {},
): TraceEvent => {
  const { lines = [], caption, ...rest } = extra
  const note = [...lines, ...(caption ? [caption] : [])].join('\n')
  return { id: `e${raw.seq}`, offsetMs: raw.t_ms, type, title, status, badges: [], note: note || undefined, ...rest }
}

/** Maps one raw backend trace event to what the timeline shows. Keeps "proposed", "validated" and "executed" distinct. */
export function mapEvent(raw: RawTraceEvent): TraceEvent {
  const d = raw.data ?? {}
  switch (raw.type) {
    case 'run_started':
      return ev(raw, 'task', 'User task', 'ok', {
        lines: [String(d.task ?? '')],
        caption: `Agent: ${d.agent?.name} · Provider: ${d.provider?.provider} / ${d.provider?.model}`,
      })
    case 'llm_call': {
      const u = d.usage ?? {}
      const tok = u.input_tokens != null ? `${u.input_tokens} in / ${u.output_tokens} out tokens` : 'token usage not available'
      const proposed = (d.proposed_tool_calls ?? []) as { name: string }[]
      return ev(raw, 'reasoning', 'Agent step', 'ok', {
        latencyMs: d.latency_ms,
        badges: proposed.length ? ['Proposed'] : [],
        lines: [...(proposed.length ? [`Proposed tools: ${proposed.map((c) => toolLabel(c.name)).join(', ')}`] : []), ...(d.text ? [short(d.text, 400)] : [])],
        caption: `${d.model} · ${tok}`,
      })
    }
    case 'tool_call':
      return ev(raw, 'tool_call', toolLabel(d.tool), 'ok', {
        tool: d.tool,
        badges: ['Sent to executor', ...((d.attempt ?? 1) > 1 ? ['Retried'] : [])],
        lines: [`Arguments: ${argsLine(d.args)}`],
        payload: d.args,
      })
    case 'tool_result': {
      const code = String(d.error?.code ?? '')
      const base = { tool: d.tool as string, latencyMs: d.duration_ms as number | undefined }
      if (d.validation_ok === false)
        return ev(raw, 'error', `${toolLabel(d.tool)} · rejected before running`, 'error', {
          ...base,
          badges: ['Validation failed', 'Not executed'],
          lines: [`Reason: ${d.error?.code} — ${d.error?.message}`],
        })
      if (d.status === 'error')
        return ev(raw, 'error', `${toolLabel(d.tool)} · ${code.toUpperCase().includes('TIMEOUT') ? 'timed out' : 'failed'}`, 'error', {
          ...base,
          badges: ['Validated', code.toUpperCase().includes('TIMEOUT') ? 'Timed out' : 'Failed'],
          lines: [`Reason: ${d.error?.code} — ${d.error?.message}${d.error?.retryable ? ' (safe to retry)' : ''}`],
        })
      if (d.status === 'awaiting_approval')
        return ev(raw, 'tool_result', `${toolLabel(d.tool)} · held for approval`, 'pending', {
          ...base,
          badges: ['Validated', 'Awaiting approval'],
          payload: d.output,
        })
      return ev(raw, 'tool_result', `${toolLabel(d.tool)} · result`, 'ok', {
        ...base,
        badges: ['Validated', 'Completed'],
        lines: d.output != null ? [`Output: ${short(d.output)}`] : [],
        payload: d.output,
      })
    }
    case 'retry':
      return ev(raw, 'retry', 'Retry scheduled', 'warning', { badges: ['Retried'], lines: [short(d, 200)] })
    case 'grounding_revision':
      return ev(raw, 'system', 'Answer revised', 'warning', { badges: ['Unsupported figure'], lines: [short(d, 240)] })
    case 'grounding_failed':
      return ev(raw, 'error', 'Answer not supported by tool output', 'error', { badges: ['Failed check'], lines: [short(d, 240)] })
    case 'provider_error':
      return ev(raw, 'error', 'Model provider error', 'error', { badges: ['Failed'], lines: [short(d, 240)] })
    case 'control_call':
      return ev(raw, 'system', 'Agent control action', 'ok', { badges: ['Control'], lines: [short(d, 240)] })
    case 'run_paused':
      return ev(raw, 'system', 'Run paused', 'pending', { badges: ['Awaiting approval'] })
    case 'approval_requested':
      return ev(raw, 'approval_request', 'Approval request', 'pending', {
        tool: d.tool,
        badges: ['Awaiting approval', 'Fictional'],
        lines: [`Action: ${toolLabel(d.tool)} · ${argsLine(d.args)}`],
        caption: `Applies only to these exact parameters · expires ${String(d.expires_at ?? '').slice(0, 19).replace('T', ' ')} UTC`,
        payload: d.args,
      })
    case 'approval_decision': {
      const ok = d.decision === 'approve'
      return ev(raw, 'approval_decision', ok ? 'Human approved' : 'Human rejected', ok ? 'ok' : 'error', { badges: [ok ? 'Approved' : 'Rejected'], caption: `By ${d.actor}` })
    }
    case 'approval_decision_rejected_by_system':
      return ev(raw, 'error', 'Decision refused by the system', 'error', { badges: ['Refused'], lines: [String(d.code ?? '')], caption: `By ${d.actor}` })
    case 'action_execution_started':
      return ev(raw, 'action', 'Executing mock action', 'pending', { badges: ['Fictional'] })
    case 'action_executed':
      return ev(raw, 'action', 'Mock action recorded', 'ok', { badges: ['Fictional', 'Completed'], lines: [short(d, 220)], payload: d })
    case 'final': {
      const bad = d.outcome === 'error' || d.outcome === 'max_steps'
      return ev(raw, 'final', 'Final response', bad ? 'error' : d.outcome === 'failed_safe' ? 'warning' : 'ok', {
        lines: [String(d.text || '—')],
        caption: `${d.llm_calls} model calls · ${d.tool_calls} tool calls`,
      })
    }
    default:
      return ev(raw, 'system', raw.type.replace(/_/g, ' '), 'ok', { payload: d })
  }
}
