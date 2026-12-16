'use client'

import useSWR from 'swr'
import { getBenchmarks, getFailures, getTrace, listApprovals, listRuns, listScenarios, listExperiments } from './api'

const opts = { revalidateOnFocus: false, shouldRetryOnError: false } as const

export const useScenarios = () => useSWR('scenarios', listScenarios, opts)
export const useRuns = () => useSWR('runs', listRuns, { ...opts, refreshInterval: 15_000 })
export const useApprovals = () => useSWR('approvals', listApprovals, { ...opts, refreshInterval: 10_000 })
export const useBenchmarks = () => useSWR('benchmarks', getBenchmarks, opts)
export const useFailures = () => useSWR('failures', getFailures, opts)
export const useExperiments = () => useSWR('experiments', listExperiments, opts)
export const useTrace = (id: string | null) => useSWR(id ? ['trace', id] : null, () => getTrace(id!), opts)

/** The headline comparison: latest offline baseline vs enhanced on the held-out test split. */
export function useHeadline() {
  const { data, error, isLoading, mutate } = useBenchmarks()
  const baseline = data?.find((r) => r.headline && r.agent === 'baseline')
  const enhanced = data?.find((r) => r.headline && r.agent === 'enhanced')
  return { rows: data, baseline, enhanced, error, isLoading, mutate }
}
