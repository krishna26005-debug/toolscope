/** Shapes returned by the FastAPI backend (read through the same-origin proxy). */
export interface RawStatus {
  public_demo: boolean
  runs_enabled: boolean
  gemini_key_configured: boolean
  live_enabled: boolean
  live_disabled_reason: string | null
  gemini_model: string | null
  live_requests_today: number | null
  live_requests_per_day_cap: number
}
export interface RawScenario { scenario_id: string; category: string; task: string; available_tools: string[]; split: string }
export interface RawMetric { applicable: number; passed: number; rate: number | null }
export interface RawExperimentListItem {
  experiment_id: string; agent: 'baseline' | 'enhanced'; split: 'dev' | 'test'; engine: string; engine_label: string; model: string
  cases: number; task_success: RawMetric; started_at: string
}
export interface RawResultRow { case_id: string; category: string; status: string; outcome: string; has_trace: boolean }
export interface RawExperiment {
  experiment_id: string; agent: 'baseline' | 'enhanced'; split: 'dev' | 'test'; engine: string; engine_label: string; model: string; started_at: string
  summary: {
    cases_total: number
    metrics: Record<string, RawMetric>
    by_category: Record<string, { cases: number; task_success: number }>
    unapproved_state_changes: number
  }
  tool_outcomes: Record<string, { completed: number; failed: number }>
  results: RawResultRow[]
}
export interface RawTraceEvent { seq: number; type: string; t_ms: number; data: Record<string, any> }
export interface RawRun {
  run_id: string; status: string; outcome: string | null; agent: 'baseline' | 'enhanced'; engine: string; engine_label?: string | null
  task: string; final_text?: string; pending_approval_id?: string | null; case_id: string | null; tool_calls?: number | null; created_at: string
}
export interface RawApproval {
  approval_id: string; run_id: string; state: string; tool: string; proposed_action: { tool: string; args: Record<string, unknown> }
  action_hash: string; created_at: string; expires_at: string; decision: { decision: string; actor: string } | null; mock_notice: string
}
export interface RawFailureCase { case_id: string; baseline: { passed: boolean; reasons: string[] }; enhanced: { passed: boolean; reasons: string[] } }
export interface RawFailureType {
  name: string; categories: string[]; expected: string; limitation: string; cases: RawFailureCase[]; baseline_failed: number; enhanced_failed: number
}
export interface RawFailures {
  available: boolean; split?: string; benchmark_version?: string; engine_label?: string
  baseline_experiment?: string; enhanced_experiment?: string; types: RawFailureType[]
}
