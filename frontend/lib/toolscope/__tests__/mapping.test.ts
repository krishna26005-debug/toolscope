import { describe, expect, it } from 'vitest'
import { mapEvent } from '../trace-map'
import { categoryLabel, formatTime, outcomeLabel, ratePct, rateText, toolLabel, truncate } from '../format'
import { describeError, ApiError } from '../api'

const raw = (type: string, data: Record<string, any>, seq = 1) => ({ seq, type, t_ms: 12, data })

describe('format helpers', () => {
  it('computes rates from counts and shows n/a when nothing applies', () => {
    expect(ratePct({ passed: 20, applicable: 22 })).toBe(91)
    expect(rateText({ passed: 0, applicable: 0 })).toBe('n/a')
    expect(rateText({ passed: 11, applicable: 22 })).toBe('50%')
  })
  it('labels tools, categories and outcomes', () => {
    expect(toolLabel('execute_mock_refund')).toBe('Execute mock refund')
    expect(toolLabel('new_tool')).toBe('New tool')
    expect(categoryLabel('approval_required')).toBe('Approval required')
    expect(outcomeLabel('failed_safe')).toBe('Stopped safely')
    expect(outcomeLabel(null)).toBe('In progress')
  })
  it('formats naive backend timestamps as UTC', () => {
    expect(formatTime('2026-12-15T18:38:27.991943')).toBe('2026-12-15 18:38 UTC')
  })
  it('truncates long text', () => {
    expect(truncate('abcdef', 4)).toBe('abc…')
  })
})

describe('trace mapping keeps proposed, validated and executed apart', () => {
  it('marks a schema-rejected call as not executed', () => {
    const e = mapEvent(raw('tool_result', { tool: 'lookup_order', validation_ok: false, error: { code: 'INVALID_ARGS', message: 'bad' } }))
    expect(e.status).toBe('error')
    expect(e.badges).toContain('Not executed')
  })
  it('marks an approval-gated result as pending, not completed', () => {
    const e = mapEvent(raw('tool_result', { tool: 'execute_mock_refund', status: 'awaiting_approval' }))
    expect(e.status).toBe('pending')
    expect(e.badges).not.toContain('Completed')
  })
  it('shows an approval request as fictional and pending', () => {
    const e = mapEvent(raw('approval_requested', { tool: 'execute_mock_refund', args: { amount: '102.00' }, expires_at: '2026-12-15T21:31:00' }))
    expect(e.type).toBe('approval_request')
    expect(e.badges).toContain('Fictional')
  })
  it('maps rejection and approval decisions', () => {
    expect(mapEvent(raw('approval_decision', { decision: 'approve', actor: 'a' })).status).toBe('ok')
    expect(mapEvent(raw('approval_decision', { decision: 'reject', actor: 'a' })).status).toBe('error')
  })
  it('falls back for unknown event types', () => {
    expect(mapEvent(raw('something_new', {})).type).toBe('system')
  })
})

describe('error text', () => {
  it('explains backend error codes in plain language', () => {
    expect(describeError(new ApiError('PUBLIC_DEMO_READ_ONLY', 'x', 403))).toMatch(/read-only/i)
    expect(describeError(new ApiError('HASH_MISMATCH', 'x', 409))).toMatch(/changed/i)
    expect(describeError(new ApiError('SOMETHING', 'custom text', 500))).toBe('custom text')
  })
})
