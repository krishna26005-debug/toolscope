/** UI-facing types. The real backend shapes live in ./raw.ts and are mapped in ./api.ts. */

export type RunMode = 'live' | 'offline' | 'recorded'
export type BackendStatus = 'checking' | 'connected' | 'unavailable'
export type RunStatus = 'completed' | 'stopped' | 'failed' | 'awaiting_approval' | 'running'

export type DataSource = 'recorded' | 'offline' | 'live' | 'backend' | 'static'

export interface HealthInfo {
  status: BackendStatus
  latencyMs?: number
  publicDemo: boolean
  runsEnabled: boolean
  geminiConfigured: boolean
  liveEnabled: boolean
  liveDisabledReason: string | null
  geminiModel: string | null
  liveRequestsToday: number | null
  liveRequestsCap: number
  message: string
}

export interface Scenario {
  id: string
  category: string
  task: string
  split: string
  tools: string[]
}

export interface RunSummary {
  id: string
  scenarioId: string | null
  title: string
  task: string
  agent: 'baseline' | 'enhanced'
  mode: RunMode
  engineLabel: string
  status: RunStatus
  outcomeLabel: string
  toolCalls: number | null
  startedAt: string
  pendingApprovalId: string | null
  finalText: string
}

export type TraceEventType =
  | 'task'
  | 'reasoning'
  | 'tool_call'
  | 'tool_result'
  | 'error'
  | 'retry'
  | 'approval_request'
  | 'approval_decision'
  | 'action'
  | 'final'
  | 'system'

export interface TraceEvent {
  id: string
  offsetMs: number
  type: TraceEventType
  title: string
  status: 'ok' | 'error' | 'pending' | 'warning'
  tool?: string
  latencyMs?: number
  badges: string[]
  payload?: unknown
  note?: string
}

export interface Trace {
  runId: string
  title: string
  agent: string
  mode: RunMode
  engineLabel: string
  status: RunStatus
  source: 'run' | 'recorded'
  events: TraceEvent[]
}

export interface Approval {
  id: string
  runId: string
  title: string
  agent: string
  action: string
  tool: string
  actionHash: string
  requestedAt: string
  expiresAt: string
  args: Record<string, unknown>
  task: string
  mockNotice: string
  status: 'pending' | 'approved' | 'rejected' | 'expired'
  rawState: string
  decidedBy: string | null
}

export type BenchmarkMetric = 'taskSuccess' | 'toolSelection' | 'toolArgs' | 'recovery' | 'approvalGate'
export interface MetricCount {
  passed: number
  applicable: number
}
export interface BenchmarkRow {
  id: string
  label: string
  agent: 'baseline' | 'enhanced'
  split: 'dev' | 'test'
  mode: RunMode
  engineLabel: string
  model: string
  cases: number
  startedAt: string
  metrics: Record<BenchmarkMetric, MetricCount>
  byCategory: { category: string; cases: number; passed: number }[]
  toolOutcomes: { tool: string; completed: number; failed: number }[]
  unapprovedStateChanges: number
  headline: boolean
}

export interface FailureCategory {
  id: string
  label: string
  baselineCount: number
  enhancedCount: number
  expected: string
  limitation: string
  categories: string[]
  cases: { id: string; baselineFailed: boolean; enhancedFailed: boolean; reasons: string[] }[]
}
export interface FailureData {
  available: boolean
  split?: string
  version?: string
  engineLabel?: string
  baselineExperiment?: string
  enhancedExperiment?: string
  types: FailureCategory[]
}

export interface StartRunInput {
  scenarioId: string
  agent: 'baseline' | 'enhanced'
  mode: 'live' | 'offline'
}
