import { createContext, useCallback, useContext, useEffect, useMemo, useState, type Dispatch, type ReactNode, type SetStateAction } from 'react'
import type { BreakoutOverrides, BreakoutSettings, RunResult } from '@/types/api'
import { toast } from '@/lib/toast'
import { useRun, useRunMutation, useSettings } from '../../api/queries'

export interface BreakoutState {
  /** editable copy of the settings, used by the next run */
  settings: BreakoutSettings | null
  setSettings: Dispatch<SetStateAction<BreakoutSettings | null>>
  /** run shown on the pages (null = the latest) */
  runId: number | null
  setRunId: Dispatch<SetStateAction<number | null>>
  run: () => void
  result: RunResult | null
  loading: boolean
  running: boolean
  error: string | undefined
}

const Ctx = createContext<BreakoutState | null>(null)

export const RUN_KEYS: (keyof BreakoutSettings & string)[] = ['capital', 'sizing_mode', 'capital_per_stock', 'target_action', 'trail_bars', 'timeframe',
  'signal_price', 'lookback_bars', 'risk_per_trade_pct', 'stop_loss_pct', 'target_pct', 'max_position_pct',
  'max_open_positions', 'near_high_tolerance_pct', 'cost_per_side_pct', 'time_stop_days',
  'time_stop_min_gain_pct', 'trail_mode', 'trail_ema_days', 'trail_pct', 'atr_stop_mult', 'market_filter', 'market_ema_days',
  'trend_filter', 'min_volume_ratio', 'volume_avg_bars', 'min_price', 'min_turnover_cr',
  'backtest_start', 'backtest_end', 'data_source', 'same_bar_rule', 'symbols']
/** Blank = rule off: sent as "" so the server clears it (other blank boxes keep the config value). */
const OPTIONAL_KEYS = new Set<string>(['time_stop_min_gain_pct'])

/** 52-week breakout state shared by its pages: editable settings, the shown run, and "run scan + backtest". */
export function BreakoutProvider({ children }: { children: ReactNode }) {
  const settingsQ = useSettings()
  const [settings, setSettings] = useState<BreakoutSettings | null>(null)
  const [runId, setRunId] = useState<number | null>(null)          // null = latest run
  const runQ = useRun(runId)
  const runM = useRunMutation()

  useEffect(() => {
    if (settingsQ.data && !settings) setSettings(settingsQ.data)
  }, [settingsQ.data, settings])

  const run = useCallback(() => {
    if (!settings) return
    const id = toast.loading('Running scan + backtest…', { description: 'The first run of the day downloads prices from Upstox (~30 s).' })
    const overrides: BreakoutOverrides = Object.fromEntries(RUN_KEYS
      .map((k) => [k, OPTIONAL_KEYS.has(k) && (settings[k] == null || settings[k] === '') ? '' : settings[k]] as const)
      .filter(([k, v]) => v !== '' || OPTIONAL_KEYS.has(k)))
    runM.mutate(overrides, {
      onSuccess: (r) => {
        setRunId(null)
        toast.success(`Run #${r.run_id ?? ''} done`, { id, description: `${r.signals.length} buy candidates · ${r.backtest.ledger.length} backtest trades` })
      },
      onError: (e) => toast.error('Run failed', { id, description: e.message }),
    })
  }, [settings, runM])

  const value = useMemo<BreakoutState>(() => ({
    settings, setSettings, runId, setRunId, run,
    result: runQ.data || null,
    loading: runQ.isLoading,
    running: runM.isPending,
    error: settingsQ.error ? `Backend not reachable: ${settingsQ.error.message}` : runM.error?.message,
  }), [settings, runId, run, runQ.data, runQ.isLoading, runM.isPending, runM.error, settingsQ.error])

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

/** 52-week breakout state (must be inside <BreakoutProvider>). */
export function useBreakout(): BreakoutState {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('useBreakout must be used inside <BreakoutProvider>')
  return ctx
}
