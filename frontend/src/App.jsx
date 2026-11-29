import { useEffect, useState } from 'react'
import { api } from './api/client'
import SettingsPanel from './components/SettingsPanel'
import SignalsTable from './components/SignalsTable'
import BacktestView from './components/BacktestView'
import ReportView from './components/ReportView'
import PortfolioView from './components/PortfolioView'

const TABS = [
  { id: 'signals', label: 'Buy candidates' },
  { id: 'portfolio', label: 'Portfolio & trades' },
  { id: 'report', label: 'Backtest report' },
  { id: 'backtest', label: 'Should I trust it?' },
]

export default function App() {
  const [settings, setSettings] = useState(null)
  const [result, setResult] = useState(null)
  const [upstox, setUpstox] = useState(null)
  const [tab, setTabState] = useState(() => {
    const h = window.location.hash.slice(1)
    return TABS.some((t) => t.id === h) ? h : 'signals'
  })
  const setTab = (id) => {
    setTabState(id)
    window.history.replaceState(null, '', `#${id}`)
  }
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')
  const [pushSheets, setPushSheets] = useState(false)
  const [showSettings, setShowSettings] = useState(true)

  useEffect(() => {
    api.settings().then((s) => {
      setSettings(s)
      setPushSheets(!!s.google_sheet_write)
    }).catch((e) => setError(`Backend not reachable: ${e.message}. Start it with: uvicorn api:app --reload --port 8000`))
    api.latest().then(setResult).catch(() => {})
    api.upstoxStatus().then(setUpstox).catch(() => {})
  }, [])

  const run = async () => {
    setRunning(true)
    setError('')
    try {
      const keys = ['capital', 'sizing_mode', 'capital_per_stock', 'target_action', 'trail_bars', 'timeframe',
        'signal_price', 'lookback_bars', 'risk_per_trade_pct', 'stop_loss_pct', 'target_pct', 'max_position_pct',
        'max_open_positions', 'near_high_tolerance_pct', 'cost_per_side_pct', 'time_stop_days',
        'backtest_start', 'backtest_end', 'data_source', 'same_bar_rule', 'symbols']
      const overrides = Object.fromEntries(keys.map((k) => [k, settings[k]]).filter(([, v]) => v !== ''))
      setResult(await api.run(overrides, pushSheets))
    } catch (e) {
      setError(e.message)
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="app">
      <header className="top">
        <div>
          <h1>NIFTY 100 · 52-Week High Breakouts</h1>
          <p className="muted">Screen today’s breakouts, size the trade, and check the backtest before you believe it.</p>
        </div>
        <div className="status">
          {upstox?.connected ? (
            <span className="badge pos">Upstox: {upstox.user_name}</span>
          ) : (
            <a className="btn" href={api.upstoxLoginUrl} title={upstox?.configured ? '' : 'Set UPSTOX_API_KEY / SECRET in backend/.env first'}>
              Connect Upstox
            </a>
          )}
          <button className="btn" onClick={() => setShowSettings((v) => !v)}>
            {showSettings ? 'Hide settings' : 'Settings'}
          </button>
        </div>
      </header>

      {error && <div className="alert neg">{error}</div>}
      {upstox?.error && <div className="alert warn">{upstox.error}</div>}

      {showSettings && (
        <SettingsPanel values={settings} onChange={setSettings} onRun={run} running={running}
          pushSheets={pushSheets} setPushSheets={setPushSheets} />
      )}

      {running && <div className="alert">Running… the first run downloads ~9 years of prices for 100 stocks (about 30s). Later runs use the cache.</div>}

      {result ? (
        <>
          {result.data_source === 'dummy' && (
            <div className="alert neg">These results use FAKE data. Don’t make decisions from them.</div>
          )}
          <div className="meta muted">
            Last run {result.run_at.replace('T', ' ')} · prices from {result.data_source}
            {result.sheet_url && <> · <a href={result.sheet_url} target="_blank" rel="noreferrer">Open Google Sheet</a></>}
            {result.sheet_error && <span className="neg"> · Sheets failed: {result.sheet_error}</span>}
          </div>
          <nav className="tabs">
            {TABS.map((t) => (
              <button key={t.id} className={tab === t.id ? 'active' : ''} onClick={() => setTab(t.id)}>
                {t.label}
                {t.id === 'signals' && ` (${result.signals.length})`}
                {t.id === 'portfolio' && result.backtest.ledger && ` (${result.backtest.ledger.length})`}
              </button>
            ))}
          </nav>
          {tab === 'signals' && <SignalsTable result={result} />}
          {tab === 'backtest' && <BacktestView result={result} />}
          {tab === 'report' && (result.backtest.report
            ? <ReportView result={result} />
            : <div className="panel muted">These results are from an older version. Press Run to refresh.</div>)}
          {tab === 'portfolio' && (result.backtest.portfolio
            ? <PortfolioView result={result} />
            : <div className="panel muted">These results are from an older version. Press Run to refresh.</div>)}
        </>
      ) : (
        !running && <div className="panel muted">No results yet. Press “Run screen + backtest”.</div>
      )}
    </div>
  )
}
