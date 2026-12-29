import type { RawExperimentListItem } from './raw'

/**
 * Which saved experiments the Benchmarks page loads. Input is newest-first.
 * A plain "newest N" cut-off let many small live batches push the offline baseline/enhanced held-out pair off the page, so the
 * newest experiment of every (agent, split, engine) group is always kept, and the remaining slots go to the newest others.
 */
export function selectExperiments(list: RawExperimentListItem[], max = 12): RawExperimentListItem[] {
  const picked = new Map<string, RawExperimentListItem>()
  for (const e of list) {
    const key = `${e.agent}|${e.split}|${e.engine}`
    if (!picked.has(key)) picked.set(key, e)
  }
  const chosen = new Set([...picked.values()].map((e) => e.experiment_id))
  const out = list.filter((e) => chosen.has(e.experiment_id))
  for (const e of list) {
    if (out.length >= Math.max(max, chosen.size)) break
    if (!chosen.has(e.experiment_id)) {
      chosen.add(e.experiment_id)
      out.push(e)
    }
  }
  return list.filter((e) => chosen.has(e.experiment_id))
}
