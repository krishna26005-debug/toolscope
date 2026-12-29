import type { RawApproval, RawExperiment, RawExperimentListItem, RawFailures, RawRun, RawScenario, RawStatus, RawTraceEvent } from './raw'
import type {
  Approval, BenchmarkMetric, BenchmarkRow, FailureData, HealthInfo, RunMode, RunStatus, RunSummary, Scenario, StartRunInput, Trace,
} from './types'
import { categoryLabel, outcomeLabel, toolLabel, truncate } from './format'
import { mapEvent } from './trace-map'
import { selectExperiments } from './select'

/**
 * Every request goes to this app's own /api proxy (app/api/[...path]/route.ts).
 * The backend URL and optional token are server-side environment variables; nothing secret reaches the browser.
 */
export class ApiError extends Error {
  constructor(public code: string, message: string, public status: number) {
    super(message)
  }
}

async function request<T>(path: string, init?: { method?: 'GET' | 'POST'; body?: unknown }): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api/${path}`, {
      method: init?.method ?? 'GET',
      headers: init?.body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: init?.body !== undefined ? JSON.stringify(init.body) : undefined,
      cache: 'no-store',
    })
  } catch {
    throw new ApiError('NETWORK', 'Could not reach the ToolScope web server.', 0)
  }
  const text = await res.text()
  let json: any = null
  try {
    json = text ? JSON.parse(text) : null
  } catch {
    /* non-JSON error page */
  }
  if (!res.ok) {
    const e = json?.error
    if (res.status === 401 && e?.code === 'UNAUTHENTICATED' && typeof window !== 'undefined') window.location.href = '/login'
    throw new ApiError(e?.code ?? `HTTP_${res.status}`, e?.message ?? 'The request failed.', res.status)
  }
  return json as T
}

/** Friendly text for the error codes the backend can return. */
export function describeError(e: unknown): string {
  if (!(e instanceof ApiError)) return e instanceof Error ? e.message : 'Something went wrong.'
  const map: Record<string, string> = {
    PUBLIC_DEMO_READ_ONLY: 'Read-only demo: this deployment only shows recorded results. Runs and approvals are disabled.',
    LIVE_DISABLED: 'Live Gemini is switched off on the backend. Use Offline simulation, which needs no key.',
    RATE_LIMITED: 'Too many requests. Wait a minute and try again.',
    UNAUTHORIZED: 'The backend rejected the request token.',
    BACKEND_UNREACHABLE: 'The ToolScope backend is not reachable. Start the API (uvicorn) and reload.',
    NETWORK: 'Could not reach the web server.',
    QUOTA_EXHAUSTED: 'Gemini quota used up. Nothing was retried. Try again after it resets, or use Offline simulation.',
    DAILY_CAP: 'The daily Gemini request cap was reached. Nothing was sent.',
    RATE_LIMIT: 'Gemini is rate limiting. Wait a minute and try again.',
    AUTH: "The Gemini key was rejected. Check the backend's local .env file.",
    LLM_CALL_LIMIT: 'The per-run model-call limit was reached; the run stopped safely.',
    EXPIRED: 'This approval expired and can no longer run.',
    HASH_MISMATCH: 'The action changed since it was shown, so the approval was refused.',
    INVALID_STATE: 'This request was already approved, rejected or expired.',
  }
  return map[e.code] ?? e.message
}

const modeOf = (engine: string): RunMode => (engine === 'gemini' ? 'live' : 'offline')

function runStatus(r: Pick<RawRun, 'status' | 'outcome'>): RunStatus {
  if (r.status === 'awaiting_approval' || r.outcome === 'paused_awaiting_approval') return 'awaiting_approval'
  if (r.status === 'running' || r.status === 'created') return 'running'
  if (r.outcome === 'error' || r.outcome === 'max_steps' || r.status === 'failed') return 'failed'
  if (r.outcome === 'failed_safe') return 'stopped'
  return 'completed'
}

function mapRun(r: RawRun): RunSummary {
  return {
    id: r.run_id,
    scenarioId: r.case_id,
    title: truncate(r.task, 70),
    task: r.task,
    agent: r.agent,
    mode: modeOf(r.engine),
    engineLabel: r.engine_label ?? (r.engine === 'gemini' ? 'LIVE Gemini API call' : 'OFFLINE SIMULATION'),
    status: runStatus(r),
    outcomeLabel: outcomeLabel(r.outcome),
    toolCalls: r.tool_calls ?? null,
    startedAt: r.created_at,
    pendingApprovalId: r.pending_approval_id ?? null,
    finalText: r.final_text ?? '',
  }
}

// ---------------------------------------------------------------- health

export async function getHealth(): Promise<HealthInfo> {
  const t0 = performance.now()
  try {
    const s = await request<RawStatus>('status')
    return {
      status: 'connected',
      latencyMs: Math.round(performance.now() - t0),
      publicDemo: s.public_demo,
      runsEnabled: s.runs_enabled,
      geminiConfigured: s.gemini_key_configured,
      liveEnabled: s.live_enabled,
      liveDisabledReason: s.live_disabled_reason,
      geminiModel: s.gemini_model,
      liveRequestsToday: s.live_requests_today,
      liveRequestsCap: s.live_requests_per_day_cap,
      message: s.public_demo ? 'Public read-only demo' : 'Local backend',
    }
  } catch (e) {
    return {
      status: 'unavailable', publicDemo: false, runsEnabled: false, geminiConfigured: false, liveEnabled: false, liveDisabledReason: null,
      geminiModel: null, liveRequestsToday: null, liveRequestsCap: 0,
      message: e instanceof ApiError && e.code === 'BACKEND_UNREACHABLE' ? 'Backend not running' : describeError(e),
    }
  }
}

// ---------------------------------------------------------------- scenarios & runs

export async function listScenarios(): Promise<Scenario[]> {
  const r = await request<{ scenarios: RawScenario[] }>('scenarios')
  return r.scenarios.map((s) => ({ id: s.scenario_id, category: s.category, task: s.task, split: s.split, tools: s.available_tools }))
}

export async function listRuns(): Promise<RunSummary[]> {
  const r = await request<{ runs: RawRun[] }>('runs')
  return r.runs.map(mapRun)
}

export async function getRun(runId: string): Promise<RunSummary> {
  return mapRun(await request<RawRun>(`runs/${encodeURIComponent(runId)}`))
}

const REC = 'rec:'
/** Recorded benchmark traces use the id "rec:<experiment>:<case>". */
export const recordedId = (exp: string, caseId: string) => `${REC}${exp}:${caseId}`

export async function getTrace(id: string): Promise<Trace> {
  if (id.startsWith(REC)) {
    const [exp, caseId] = id.slice(REC.length).split(':')
    const r = await request<any>(`experiments/${encodeURIComponent(exp)}/cases/${encodeURIComponent(caseId)}/trace`)
    const events = (r.trace?.events ?? []) as RawTraceEvent[]
    return {
      runId: id,
      title: `${r.case_id} · ${categoryLabel(r.category)}`,
      agent: r.agent,
      mode: r.simulated ? 'recorded' : 'recorded',
      engineLabel: r.engine_label,
      status: runStatus({ status: r.status, outcome: r.outcome }),
      source: 'recorded',
      events: events.map(mapEvent),
    }
  }
  const [run, trace] = await Promise.all([
    getRun(id),
    request<{ events: RawTraceEvent[] }>(`runs/${encodeURIComponent(id)}/trace`),
  ])
  return {
    runId: run.id, title: run.title, agent: run.agent, mode: run.mode, engineLabel: run.engineLabel, status: run.status, source: 'run',
    events: trace.events.map(mapEvent),
  }
}

export async function startRun(input: StartRunInput): Promise<RunSummary> {
  const r = await request<RawRun>('runs', {
    method: 'POST',
    body: { scenario_id: input.scenarioId, agent: input.agent, engine: input.mode === 'live' ? 'gemini' : 'offline_sim' },
  })
  return mapRun(r)
}

// ---------------------------------------------------------------- approvals

const STATE_TO_STATUS: Record<string, Approval['status']> = {
  PREPARED: 'pending', AWAITING_APPROVAL: 'pending', APPROVED: 'approved', EXECUTING: 'approved', EXECUTED: 'approved',
  FAILED: 'approved', REJECTED: 'rejected', EXPIRED: 'expired',
}

function mapApproval(a: RawApproval, run: RunSummary | undefined): Approval {
  const args = a.proposed_action.args
  const money = args.amount ? ` $${args.amount}` : ''
  return {
    id: a.approval_id, runId: a.run_id, title: run?.title ?? a.run_id, agent: run?.agent ?? '—',
    action: `${toolLabel(a.tool)}${money}${args.order_id ? ` · order ${args.order_id}` : ''}`,
    tool: a.tool, actionHash: a.action_hash, requestedAt: a.created_at, expiresAt: a.expires_at, args,
    task: run?.task ?? '', mockNotice: a.mock_notice, status: STATE_TO_STATUS[a.state] ?? 'expired', rawState: a.state,
    decidedBy: a.decision?.actor ?? null,
  }
}

export async function listApprovals(): Promise<Approval[]> {
  const [a, runs] = await Promise.all([request<{ approvals: RawApproval[] }>('approvals'), listRuns().catch(() => [] as RunSummary[])])
  const byId = new Map(runs.map((r) => [r.id, r]))
  return a.approvals.map((x) => mapApproval(x, byId.get(x.run_id)))
}

/** The backend re-checks the action hash, expiry and state; the browser only forwards the hash it displayed. */
export async function decideApproval(a: Approval, decision: 'approve' | 'reject'): Promise<void> {
  await request(`runs/${encodeURIComponent(a.runId)}/${decision}`, {
    method: 'POST',
    body: { action_hash: a.actionHash, actor: 'dashboard-reviewer' },
  })
}

// ---------------------------------------------------------------- benchmarks

const METRIC_KEYS: Record<BenchmarkMetric, string> = {
  taskSuccess: 'task_success', toolSelection: 'tool_selection', toolArgs: 'tool_args', recovery: 'recovery', approvalGate: 'approval_behavior',
}

function mapExperiment(e: RawExperiment): BenchmarkRow {
  const metric = (k: BenchmarkMetric) => {
    const m = e.summary.metrics[METRIC_KEYS[k]]
    return { passed: m?.passed ?? 0, applicable: m?.applicable ?? 0 }
  }
  const mode: RunMode = e.engine === 'gemini' ? 'live' : 'offline'
  const agent = e.agent === 'enhanced' ? 'Enhanced' : 'Baseline'
  return {
    id: e.experiment_id,
    label: `${agent} · ${e.split === 'test' ? 'held-out test' : 'dev'} · ${mode === 'live' ? 'live Gemini' : 'offline sim'}`,
    agent: e.agent, split: e.split, mode, engineLabel: e.engine_label, model: e.model, cases: e.summary.cases_total, startedAt: e.started_at,
    metrics: { taskSuccess: metric('taskSuccess'), toolSelection: metric('toolSelection'), toolArgs: metric('toolArgs'), recovery: metric('recovery'), approvalGate: metric('approvalGate') },
    byCategory: Object.entries(e.summary.by_category).map(([category, v]) => ({ category, cases: v.cases, passed: v.task_success })),
    toolOutcomes: Object.entries(e.tool_outcomes ?? {}).map(([tool, v]) => ({ tool, ...v })),
    unapprovedStateChanges: e.summary.unapproved_state_changes,
    headline: false,
  }
}

export async function listExperiments(): Promise<RawExperimentListItem[]> {
  return (await request<{ experiments: RawExperimentListItem[] }>('experiments')).experiments
}

export async function getBenchmarks(): Promise<BenchmarkRow[]> {
  const list = await listExperiments()
  const details = await Promise.all(selectExperiments(list).map((x) => request<RawExperiment>(`experiments/${x.experiment_id}`)))
  const rows = details.map(mapExperiment)
  // The headline comparison: the latest offline baseline and enhanced runs on the held-out test split.
  for (const agent of ['baseline', 'enhanced'] as const) {
    const h = rows.find((r) => r.agent === agent && r.split === 'test' && r.mode === 'offline')
    if (h) h.headline = true
  }
  const rank = (r: BenchmarkRow) => (r.headline ? 0 : r.mode === 'offline' ? 1 : 2)
  return rows.sort((a, b) => rank(a) - rank(b) || (a.agent === b.agent ? 0 : a.agent === 'baseline' ? -1 : 1))
}

/** Latest dev-split offline experiment for an agent, used to replay a recorded case. */
export async function findRecordedExperiment(agent: 'baseline' | 'enhanced'): Promise<string | null> {
  const list = await listExperiments()
  return list.find((e) => e.agent === agent && e.split === 'dev' && e.engine === 'offline_sim')?.experiment_id ?? null
}

export async function listRecordedCases(experimentId: string): Promise<{ caseId: string; category: string; outcome: string; hasTrace: boolean }[]> {
  const e = await request<RawExperiment>(`experiments/${encodeURIComponent(experimentId)}`)
  return e.results.map((r) => ({ caseId: r.case_id, category: r.category, outcome: r.outcome, hasTrace: r.has_trace }))
}

// ---------------------------------------------------------------- failures

export async function getFailures(): Promise<FailureData> {
  const f = await request<RawFailures>('analysis/failures')
  return {
    available: f.available, split: f.split, version: f.benchmark_version, engineLabel: f.engine_label,
    baselineExperiment: f.baseline_experiment, enhancedExperiment: f.enhanced_experiment,
    types: (f.types ?? []).map((t) => ({
      id: t.name, label: t.name, baselineCount: t.baseline_failed, enhancedCount: t.enhanced_failed, expected: t.expected,
      limitation: t.limitation, categories: t.categories,
      cases: t.cases.map((c) => ({
        id: c.case_id, baselineFailed: !c.baseline.passed, enhancedFailed: !c.enhanced.passed,
        reasons: [...(c.baseline.passed ? [] : c.baseline.reasons.map((r) => `Baseline: ${r}`)), ...(c.enhanced.passed ? [] : c.enhanced.reasons.map((r) => `Enhanced: ${r}`))],
      })),
    })),
  }
}
