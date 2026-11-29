import { useCallback, useEffect, useState } from 'react'
import {
  LuChartCandlestick, LuCircleHelp, LuDatabase, LuFileChartColumn, LuLayoutDashboard, LuLogIn, LuMenu,
  LuBriefcase, LuPlay, LuPlugZap, LuRadar, LuSettings, LuShieldCheck, LuShoppingCart, LuWallet, LuX,
} from 'react-icons/lu'
import { api } from './api/client'
import Info from './components/Info'
import SignalsTable from './components/SignalsTable'
import BacktestView from './components/BacktestView'
import ReportView from './components/ReportView'
import PortfolioView from './components/PortfolioView'
import DashboardPage from './pages/DashboardPage'
import OrdersPage from './pages/OrdersPage'
import HoldingsPage from './pages/HoldingsPage'
import TallyPage from './pages/TallyPage'
import SettingsPage from './pages/SettingsPage'
import HelpPage from './pages/HelpPage'

const PAGES = [
  { id: 'dashboard', label: 'Dashboard', icon: LuLayoutDashboard },
  { id: 'scanner', label: 'Buy candidates', icon: LuRadar, needsResult: true },
  { id: 'orders', label: 'Orders', icon: LuShoppingCart },
  { id: 'holdings', label: 'Holdings & positions', icon: LuBriefcase },
  { id: 'tally', label: 'Upstox check', icon: LuPlugZap },
  { id: 'portfolio', label: 'Backtest trades', icon: LuWallet, needsResult: true },
  { id: 'report', label: 'Backtest report', icon: LuFileChartColumn, needsResult: true },
  { id: 'trust', label: 'Should I trust it?', icon: LuShieldCheck, needsResult: true },
  { id: 'settings', label: 'Settings', icon: LuSettings },
  { id: 'help', label: 'Glossary', icon: LuCircleHelp },
]

const RUN_KEYS = ['capital', 'sizing_mode', 'capital_per_stock', 'target_action', 'trail_bars', 'timeframe',
  'signal_price', 'lookback_bars', 'risk_per_trade_pct', 'stop_loss_pct', 'target_pct', 'max_position_pct',
  'max_open_positions', 'near_high_tolerance_pct', 'cost_per_side_pct', 'time_stop_days',
  'backtest_start', 'backtest_end', 'data_source', 'same_bar_rule', 'symbols']

const pageFromHash = () => {
  const id = window.location.hash.replace(/^#\/?/, '')
  return PAGES.some((p) => p.id === id) ? id : 'dashboard'
}

export default function App() {
  const [page, setPage] = useState(pageFromHash)
  const [navOpen, setNavOpen] = useState(false)
  const [settings, setSettings] = useState(null)
  const [result, setResult] = useState(null)
  const [upstox, setUpstox] = useState(null)
  const [storage, setStorage] = useState(null)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const onHash = () => { setPage(pageFromHash()); setNavOpen(false) }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    api.settings().then(setSettings)
      .catch((e) => setError(`Backend not reachable: ${e.message}. Start it with ./dev.sh`))
    api.latest().then(setResult).catch(() => {})
    api.upstoxStatus().then(setUpstox).catch(() => {})
    api.storageStatus().then(setStorage).catch(() => {})
  }, [])

  const run = useCallback(async () => {
    if (!settings) return
    setRunning(true)
    setError('')
    try {
      const overrides = Object.fromEntries(RUN_KEYS.map((k) => [k, settings[k]]).filter(([, v]) => v !== ''))
      setResult(await api.run(overrides))
      api.storageStatus().then(setStorage).catch(() => {})
    } catch (e) {
      setError(e.message)
    } finally {
      setRunning(false)
    }
  }, [settings])

  const current = PAGES.find((p) => p.id === page)
  const needsRun = current.needsResult && !result

  return (
    <div className="shell">
      <aside className={`sidebar ${navOpen ? 'open' : ''}`} aria-label="Main menu">
        <div className="brand">
          <LuChartCandlestick aria-hidden />
          <div>
            <strong>52W Breakouts</strong>
            <span className="muted small">NIFTY 100 · LearnApp system</span>
          </div>
          <button className="icon-btn nav-close" onClick={() => setNavOpen(false)} aria-label="Close menu"><LuX /></button>
        </div>
        <nav>
          {PAGES.map(({ id, label, icon: Icon }) => (
            <a key={id} href={`#/${id}`} className={page === id ? 'active' : ''} aria-current={page === id ? 'page' : undefined}>
              <Icon aria-hidden /> <span>{label}</span>
              {id === 'scanner' && result && <span className="count">{result.signals.length}</span>}
            </a>
          ))}
        </nav>
        <div className="side-foot small">
          <div className="mode live">
            Real Upstox orders <Info term="live" />
          </div>
        </div>
      </aside>
      {navOpen && <div className="scrim" onClick={() => setNavOpen(false)} aria-hidden />}

      <div className="main">
        <header className="topbar">
          <button className="icon-btn nav-open" onClick={() => setNavOpen(true)} aria-label="Open menu"><LuMenu /></button>
          <h1>{current.label}</h1>
          <div className="status">
            {storage && <a className="chip" href="#/settings" title={storage.path}><LuDatabase aria-hidden /> {storage.runs} runs · {storage.size_mb} MB</a>}
            {upstox?.connected
              ? <span className="chip pos">Upstox: {upstox.user_name}</span>
              : <a className="chip" href={api.upstoxLoginUrl}><LuLogIn aria-hidden /> Connect Upstox</a>}
            <button className="primary" onClick={run} disabled={running || !settings}>
              <LuPlay aria-hidden /> {running ? 'Running…' : 'Run scan + backtest'}
            </button>
          </div>
        </header>

        <div className="content">
          {error && <div className="alert neg">{error}</div>}
          {upstox?.error && <div className="alert warn">{upstox.error}</div>}
          {running && <div className="alert">Running… the first run downloads ~9 years of prices for 100 stocks (about 30 s).</div>}
          {result && (
            <div className="meta muted small">
              Last run {String(result.run_at).replace('T', ' ')} · prices from {result.data_source}
              {result.run_id && <> · run #{result.run_id} saved in backend/db</>}
              {result.storage_error && <span className="warn"> · not saved: {result.storage_error}</span>}
            </div>
          )}
          {result?.data_source === 'dummy' && <div className="alert neg">These results use FAKE data. Don’t make decisions from them.</div>}

          {needsRun ? (
            <section className="panel empty-state">
              <p className="muted">No results yet.</p>
              <button className="primary" onClick={run} disabled={running}><LuPlay aria-hidden /> Run scan + backtest</button>
            </section>
          ) : (
            <>
              {page === 'dashboard' && <DashboardPage result={result} onRun={run} running={running} />}
              {page === 'scanner' && <SignalsTable result={result} />}
              {page === 'orders' && <OrdersPage />}
              {page === 'holdings' && <HoldingsPage />}
              {page === 'tally' && <TallyPage />}
              {page === 'portfolio' && <PortfolioView result={result} />}
              {page === 'report' && <ReportView result={result} />}
              {page === 'trust' && <BacktestView result={result} />}
              {page === 'settings' && (
                <SettingsPage settings={settings} setSettings={setSettings} onRun={run} running={running} upstox={upstox}
                  currentRunId={result?.run_id} onOpenRun={setResult} />
              )}
              {page === 'help' && <HelpPage />}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
