import { useState, type ReactNode } from 'react'
import { LuLoaderCircle, LuPlay } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import BacktestView from '../../components/BacktestView'
import PortfolioView from '../../components/PortfolioView'
import ReportView from '../../components/ReportView'
import RunHistory from '../../components/RunHistory'
import SettingsPanel from '../../components/SettingsPanel'
import SignalsTable from '../../components/SignalsTable'
import Tabs from '../../components/Tabs'
import DashboardPage from '../../pages/DashboardPage'
import ToolPortfolioPage from '../../pages/ToolPortfolioPage'
import WeeklyPlanPage from '../../pages/WeeklyPlanPage'
import { RUN_KEYS, useBreakout } from './BreakoutContext'
import StaleNotice from '../../components/StaleNotice'
import { changedSettings } from '@/lib/settingsDiff'

/** "Run scan + backtest" (shown in the header on 52-week pages). */
export function RunButton({ size = 'sm', label = true }: { size?: 'sm' | 'default'; label?: boolean }) {
  const b = useBreakout()
  return (
    <Button size={size} onClick={b.run} disabled={b.running || !b.settings}>
      {b.running ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />}
      {label && <span className="hidden sm:inline">{b.running ? 'Running…' : 'Run scan + backtest'}</span>}
    </Button>
  )
}

function RunInfo() {
  const { result: r, error, settings, run, running, runId } = useBreakout()
  // only compare against the newest run (an older run opened from "Saved runs" is meant to differ)
  const changed = r && !runId && !running ? changedSettings(settings, r.settings || {}, RUN_KEYS) : []
  return (
    <>
      <StaleNotice changed={changed} onRun={run} running={running} />
      {error && <Alert variant="destructive"><AlertTitle>Something went wrong</AlertTitle><AlertDescription>{error}</AlertDescription></Alert>}
      {r && (
        <p className="text-xs text-muted-foreground">
          Showing run #{r.run_id ?? '—'} · {String(r.run_at).replace('T', ' ').slice(0, 16)} · prices from {r.data_source}
          {r.storage_error && <span className="text-warning"> · not saved: {r.storage_error}</span>}
        </p>
      )}
      {r?.data_source === 'dummy' && (
        <Alert variant="destructive"><AlertTitle>Test data</AlertTitle><AlertDescription>These results use fake prices. Don’t make decisions from them.</AlertDescription></Alert>
      )}
    </>
  )
}

/** Pages that need a run show this until there is one. */
function NeedsRun({ children }: { children: ReactNode }) {
  const b = useBreakout()
  if (b.loading) return <div className="flex justify-center p-8 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>
  if (!b.result) {
    return (
      <div className="flex flex-col items-start gap-3 rounded-xl border border-dashed p-6 sm:p-8">
        <h2 className="text-lg font-semibold">No results yet</h2>
        <p className="text-sm text-muted-foreground">Run the scan and backtest once. It finds today’s 52-week-high breakouts and tests the rules on past data.</p>
        <RunButton size="default" />
      </div>
    )
  }
  return <div className="space-y-4"><RunInfo />{children}</div>
}

export function Overview() {
  const b = useBreakout()
  return <NeedsRun><DashboardPage result={b.result} onRun={b.run} running={b.running} /></NeedsRun>
}

export function Signals({ canBuy = false }: { canBuy?: boolean }) {
  const b = useBreakout()
  return <NeedsRun>{b.result && <SignalsTable result={b.result} canBuy={canBuy} />}</NeedsRun>
}

type TodayTab = 'overview' | 'candidates'
const TODAY_TABS: { id: TodayTab; label: string }[] = [{ id: 'overview', label: 'Overview' }, { id: 'candidates', label: 'Buy candidates' }]

/** Today: the latest scan's overview and the stocks to buy now (each buy opens the confirmation popup). */
export function Today({ params }: { params?: Record<string, string> }) {
  const [tab, setTab] = useState<TodayTab>(params?.tab === 'candidates' ? 'candidates' : 'overview')
  return (
    <div className="space-y-4">
      <Tabs value={tab} onChange={setTab} items={TODAY_TABS} />
      {tab === 'overview' ? <Overview /> : <Signals />}
    </div>
  )
}

/** 52-week dashboard: the weekly plan, the tool's positions, and today's scan with the stocks to buy. */
export function Dashboard({ params }: { params?: Record<string, string> }) {
  return (
    <div className="space-y-4">
      <WeeklyPlanPage />
      <ToolPortfolioPage />
      <Today params={params} />
    </div>
  )
}

type BacktestTab = 'report' | 'trades' | 'trust' | 'history'
const BT_TABS: { id: BacktestTab; label: string }[] = [
  { id: 'report', label: 'Report' },
  { id: 'trades', label: 'Trades' },
  { id: 'trust', label: 'Can I trust it?' },
  { id: 'history', label: 'Saved runs' },
]

export function Backtest({ params }: { params?: Record<string, string> }) {
  const b = useBreakout()
  const [tab, setTab] = useState<BacktestTab>(BT_TABS.find((t) => t.id === params?.tab)?.id ?? 'report')
  return (
    <div className="space-y-4">
      <Tabs value={tab} onChange={setTab} items={BT_TABS} />
      {tab === 'history'
        ? <RunHistory currentRunId={b.result?.run_id} onOpen={(id: number) => { b.setRunId(id); setTab('report') }} />
        : (
          <NeedsRun>
            {tab === 'report' && b.result && <ReportView result={b.result} />}
            {tab === 'trades' && b.result && <PortfolioView result={b.result} />}
            {tab === 'trust' && b.result && <BacktestView result={b.result} />}
          </NeedsRun>
        )}
    </div>
  )
}

export function StrategySettings() {
  const b = useBreakout()
  if (!b.settings) return <div className="flex justify-center p-8 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>
  return <SettingsPanel values={b.settings} onChange={b.setSettings} onRun={b.run} running={b.running} />
}
