import { useCallback, useEffect, useState } from 'react'
import { useTheme } from 'next-themes'
import { toast } from 'sonner'
import {
  LuBriefcase, LuChartCandlestick, LuCircleHelp, LuDatabase, LuFileChartColumn, LuLayoutDashboard, LuLoaderCircle,
  LuLogOut, LuMoon, LuPackage, LuPlay, LuPlugZap, LuRadar, LuSettings, LuShieldCheck, LuShoppingCart, LuSun, LuWallet,
} from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader,
  SidebarInset, SidebarMenu, SidebarMenuBadge, SidebarMenuButton, SidebarMenuItem, SidebarProvider, SidebarRail,
  SidebarTrigger,
} from '@/components/ui/sidebar'
import { useRun, useRunMutation, useSettings, useStorage, useUpstoxStatus } from './api/queries'
import SignalsTable from './components/SignalsTable'
import BacktestView from './components/BacktestView'
import ReportView from './components/ReportView'
import PortfolioView from './components/PortfolioView'
import DashboardPage from './pages/DashboardPage'
import OrdersPage from './pages/OrdersPage'
import ToolPortfolioPage from './pages/ToolPortfolioPage'
import HoldingsPage from './pages/HoldingsPage'
import TallyPage from './pages/TallyPage'
import SettingsPage from './pages/SettingsPage'
import HelpPage from './pages/HelpPage'
import UpstoxConnect, { useUpstoxRedirectResult } from './components/UpstoxConnect'
import InstallAppButton from './components/InstallAppButton'
import { useAuth } from './auth/AuthProvider'

const GROUPS = [
  { label: 'Trade', pages: [
    { id: 'dashboard', label: 'Dashboard', icon: LuLayoutDashboard },
    { id: 'scanner', label: 'Buy candidates', icon: LuRadar, needsResult: true },
    { id: 'tool', label: 'Tool portfolio', icon: LuPackage },
    { id: 'orders', label: 'Orders', icon: LuShoppingCart },
    { id: 'holdings', label: 'Holdings & positions', icon: LuBriefcase },
  ] },
  { label: 'Backtest', pages: [
    { id: 'portfolio', label: 'Backtest trades', icon: LuWallet, needsResult: true },
    { id: 'report', label: 'Backtest report', icon: LuFileChartColumn, needsResult: true },
    { id: 'trust', label: 'Should I trust it?', icon: LuShieldCheck, needsResult: true },
  ] },
  { label: 'System', pages: [
    { id: 'tally', label: 'Upstox check', icon: LuPlugZap },
    { id: 'settings', label: 'Settings', icon: LuSettings },
    { id: 'help', label: 'Glossary', icon: LuCircleHelp },
  ] },
]
const PAGES = GROUPS.flatMap((g) => g.pages)

const RUN_KEYS = ['capital', 'sizing_mode', 'capital_per_stock', 'target_action', 'trail_bars', 'timeframe',
  'signal_price', 'lookback_bars', 'risk_per_trade_pct', 'stop_loss_pct', 'target_pct', 'max_position_pct',
  'max_open_positions', 'near_high_tolerance_pct', 'cost_per_side_pct', 'time_stop_days',
  'backtest_start', 'backtest_end', 'data_source', 'same_bar_rule', 'symbols']

const pageFromHash = () => {
  const id = window.location.hash.replace(/^#\/?/, '')
  return PAGES.some((p) => p.id === id) ? id : 'dashboard'
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme()
  const dark = resolvedTheme !== 'light'
  return (
    <SidebarMenuButton onClick={() => setTheme(dark ? 'light' : 'dark')} tooltip={dark ? 'Light mode' : 'Dark mode'}>
      {dark ? <LuSun /> : <LuMoon />}<span>{dark ? 'Light mode' : 'Dark mode'}</span>
    </SidebarMenuButton>
  )
}

function AppSidebar({ page, result, storage }) {
  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" asChild>
              <a href="#/dashboard">
                <div className="flex aspect-square size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                  <LuChartCandlestick className="size-4" />
                </div>
                <div className="grid flex-1 text-left leading-tight">
                  <span className="truncate font-semibold">52W Breakouts</span>
                  <span className="truncate text-xs text-muted-foreground">NIFTY 100 · Upstox</span>
                </div>
              </a>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        {GROUPS.map((g) => (
          <SidebarGroup key={g.label}>
            <SidebarGroupLabel>{g.label}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {g.pages.map(({ id, label, icon: Icon }) => (
                  <SidebarMenuItem key={id}>
                    <SidebarMenuButton asChild isActive={page === id} tooltip={label}>
                      <a href={`#/${id}`}><Icon /><span>{label}</span></a>
                    </SidebarMenuButton>
                    {id === 'scanner' && result && <SidebarMenuBadge>{result.signals.length}</SidebarMenuBadge>}
                  </SidebarMenuItem>
                ))}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}
      </SidebarContent>
      <SidebarFooter className="pb-[max(0.5rem,env(safe-area-inset-bottom))]">
        <SidebarMenu>
          {storage && (
            <SidebarMenuItem>
              <SidebarMenuButton asChild tooltip={`${storage.runs} runs · ${storage.size_mb} MB`}>
                <a href="#/settings"><LuDatabase /><span>{storage.runs} runs · {storage.size_mb} MB</span></a>
              </SidebarMenuButton>
            </SidebarMenuItem>
          )}
          <InstallAppButton />
          <SidebarMenuItem><ThemeToggle /></SidebarMenuItem>
          <SidebarMenuItem><SignOutButton /></SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}

function SignOutButton() {
  const { user, signOut } = useAuth()
  return (
    <SidebarMenuButton onClick={signOut} tooltip={`Sign out ${user?.email || ''}`}>
      <LuLogOut /><span className="truncate">Sign out <span className="text-muted-foreground">{user?.email}</span></span>
    </SidebarMenuButton>
  )
}

export default function App() {
  const [page, setPage] = useState(pageFromHash)
  const [runId, setRunId] = useState(null)          // null = latest run
  const settingsQ = useSettings()
  const [settings, setSettings] = useState(null)    // editable copy for the next run
  const runQ = useRun(runId)
  const result = runQ.data || null
  const upstox = useUpstoxStatus().data
  const storage = useStorage().data
  const runM = useRunMutation()
  const running = runM.isPending
  useUpstoxRedirectResult()
  const error = settingsQ.error ? `Backend not reachable: ${settingsQ.error.message}. Start it with ./dev.sh` : runM.error?.message

  useEffect(() => {
    if (settingsQ.data && !settings) setSettings(settingsQ.data)
  }, [settingsQ.data, settings])

  useEffect(() => {
    const onHash = () => setPage(pageFromHash())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const run = useCallback(() => {
    if (!settings) return
    const id = toast.loading('Running scan + backtest…', { description: 'The first run of the day downloads prices from Upstox (~30 s).' })
    const overrides = Object.fromEntries(RUN_KEYS.map((k) => [k, settings[k]]).filter(([, v]) => v !== ''))
    runM.mutate(overrides, {
      onSuccess: (r) => {
        setRunId(null)
        toast.success(`Run #${r.run_id ?? ''} done`, { id, description: `${r.signals.length} buy candidates · ${r.backtest.ledger.length} backtest trades` })
      },
      onError: (e) => toast.error('Run failed', { id, description: e.message }),
    })
  }, [settings, runM])

  const current = PAGES.find((p) => p.id === page)
  const needsRun = current.needsResult && !result

  return (
    <SidebarProvider>
      <AppSidebar page={page} result={result} storage={storage} />
      <SidebarInset className="min-w-0">
        <header className="sticky top-0 z-10 flex h-14 shrink-0 items-center gap-2 border-b bg-background/80 px-3 backdrop-blur sm:px-4">
          <SidebarTrigger className="-ml-1" />
          <Separator orientation="vertical" className="mr-1 data-[orientation=vertical]:h-4" />
          <h1 className="truncate text-base font-semibold">{current.label}</h1>
          <div className="ml-auto flex items-center gap-2">
            <UpstoxConnect status={upstox} />
            <Button size="sm" onClick={run} disabled={running || !settings}>
              {running ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />}
              <span className="hidden sm:inline">{running ? 'Running…' : 'Run scan + backtest'}</span>
            </Button>
          </div>
        </header>

        <main className="flex min-w-0 flex-1 flex-col gap-4 p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:p-4 md:p-6">
          {error && <Alert variant="destructive"><AlertTitle>Something went wrong</AlertTitle><AlertDescription>{error}</AlertDescription></Alert>}
          {upstox?.error && <Alert><AlertTitle>Upstox</AlertTitle><AlertDescription>{upstox.error}</AlertDescription></Alert>}
          {result && (
            <p className="text-xs text-muted-foreground">
              Last run {String(result.run_at).replace('T', ' ')} · prices from {result.data_source}
              {result.run_id && <> · run #{result.run_id} saved</>}
              {result.storage_error && <span className="text-warning"> · not saved: {result.storage_error}</span>}
            </p>
          )}
          {result?.data_source === 'dummy' && (
            <Alert variant="destructive"><AlertTitle>Test data</AlertTitle><AlertDescription>These results use fake prices. Don’t make decisions from them.</AlertDescription></Alert>
          )}

          {needsRun ? (
            <div className="flex flex-col items-start gap-3 rounded-xl border border-dashed p-8">
              <p className="text-muted-foreground">No results yet.</p>
              <Button onClick={run} disabled={running}><LuPlay /> Run scan + backtest</Button>
            </div>
          ) : (
            <>
              {page === 'dashboard' && <DashboardPage result={result} onRun={run} running={running} />}
              {page === 'scanner' && <SignalsTable result={result} />}
              {page === 'tool' && <ToolPortfolioPage />}
              {page === 'orders' && <OrdersPage />}
              {page === 'holdings' && <HoldingsPage />}
              {page === 'tally' && <TallyPage />}
              {page === 'portfolio' && <PortfolioView result={result} />}
              {page === 'report' && <ReportView result={result} />}
              {page === 'trust' && <BacktestView result={result} />}
              {page === 'settings' && (
                <SettingsPage settings={settings} setSettings={setSettings} onRun={run} running={running} upstox={upstox}
                  currentRunId={result?.run_id} onOpenRun={setRunId} />
              )}
              {page === 'help' && <HelpPage />}
            </>
          )}
        </main>
      </SidebarInset>
    </SidebarProvider>
  )
}
