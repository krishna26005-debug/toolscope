import { describe, expect, it } from 'vitest'
import { selectExperiments } from '../select'
import type { RawExperimentListItem } from '../raw'

const exp = (id: string, agent: 'baseline' | 'enhanced', split: 'dev' | 'test', engine: string): RawExperimentListItem => ({
  experiment_id: id, agent, split, engine, engine_label: engine, model: 'm', cases: 22, task_success: { passed: 1, applicable: 2, rate: 0.5 }, started_at: id,
})

describe('selectExperiments', () => {
  it('keeps the old offline baseline/enhanced held-out pair even when many newer live batches exist', () => {
    const live = Array.from({ length: 20 }, (_, i) => exp(`live${i}`, 'baseline', 'test', 'gemini'))
    const list = [...live, exp('offE', 'enhanced', 'test', 'offline_sim'), exp('offB', 'baseline', 'test', 'offline_sim')]
    const ids = selectExperiments(list, 12).map((e) => e.experiment_id)
    expect(ids).toContain('offE')
    expect(ids).toContain('offB')
    expect(ids.length).toBeLessThanOrEqual(12)
  })

  it('keeps newest-first order, includes every distinct group, and fills spare slots with the newest others', () => {
    const list = [exp('a1', 'baseline', 'dev', 'gemini'), exp('a2', 'baseline', 'dev', 'gemini'), exp('b1', 'enhanced', 'dev', 'gemini'), exp('a3', 'baseline', 'dev', 'gemini')]
    expect(selectExperiments(list, 3).map((e) => e.experiment_id)).toEqual(['a1', 'a2', 'b1'])
    expect(selectExperiments(list, 12).map((e) => e.experiment_id)).toEqual(['a1', 'a2', 'b1', 'a3'])
    expect(selectExperiments([], 12)).toEqual([])
  })
})
