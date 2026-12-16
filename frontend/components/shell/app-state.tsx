'use client'

import { createContext, useCallback, useContext, useMemo, useState } from 'react'
import useSWR from 'swr'
import { getHealth } from '@/lib/toolscope/api'
import type { BackendStatus, HealthInfo, RunMode } from '@/lib/toolscope/types'

interface AppState {
  runMode: RunMode
  setRunMode: (mode: RunMode) => void
  backendStatus: BackendStatus
  health: HealthInfo | undefined
  refreshHealth: () => void
  /** Whether the backend lets this browser start runs / decide approvals at all. */
  runsEnabled: boolean
  liveAvailable: boolean
  /** Plain-language reason Live Gemini is unavailable, or null when it is available. */
  liveBlockedReason: string | null
}

const AppStateContext = createContext<AppState | null>(null)

export const RUN_MODE_META: Record<RunMode, { label: string; short: string; description: string }> = {
  live: { label: 'Live Gemini', short: 'Live', description: 'Calls Gemini from the backend (key stays server-side). Uses your limited free-tier quota.' },
  offline: { label: 'Offline simulation', short: 'Offline', description: 'Runs the backend with a deterministic scripted stand-in. Not an LLM; no API calls, no quota.' },
  recorded: { label: 'Recorded runs', short: 'Recorded', description: 'Replays the trace saved in a benchmark experiment. Nothing is executed.' },
}

export function AppStateProvider({ children }: { children: React.ReactNode }) {
  const [runMode, setRunModeState] = useState<RunMode>('recorded')
  const { data: health, isLoading, mutate } = useSWR('health', getHealth, { refreshInterval: 30_000 })

  const backendStatus: BackendStatus = isLoading || !health ? 'checking' : health.status
  const runsEnabled = backendStatus === 'connected' && Boolean(health?.runsEnabled)
  const liveAvailable = runsEnabled && Boolean(health?.liveEnabled)
  const liveBlockedReason = liveAvailable
    ? null
    : backendStatus !== 'connected'
      ? 'The backend is not reachable.'
      : health?.publicDemo
        ? 'This is a read-only public demo.'
        : (health?.liveDisabledReason ?? 'Live Gemini is not enabled on the backend.')

  const setRunMode = useCallback(
    (mode: RunMode) => {
      if (mode === 'live' && !liveAvailable) return
      setRunModeState(mode)
    },
    [liveAvailable],
  )

  const value = useMemo<AppState>(
    () => ({
      runMode: runMode === 'live' && !liveAvailable ? 'offline' : runMode,
      setRunMode,
      backendStatus,
      health,
      refreshHealth: () => void mutate(),
      runsEnabled,
      liveAvailable,
      liveBlockedReason,
    }),
    [runMode, setRunMode, backendStatus, health, mutate, runsEnabled, liveAvailable, liveBlockedReason],
  )

  return <AppStateContext.Provider value={value}>{children}</AppStateContext.Provider>
}

export function useAppState() {
  const ctx = useContext(AppStateContext)
  if (!ctx) throw new Error('useAppState must be used within AppStateProvider')
  return ctx
}
