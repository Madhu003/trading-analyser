import { useEffect, useState } from 'react'
import { LuCircleCheck, LuDatabase, LuLogIn } from 'react-icons/lu'
import { api } from '../api/client'
import DataTable from '../components/DataTable'
import Info from '../components/Info'
import SettingsPanel from '../components/SettingsPanel'
import { pct } from '../format'

export default function SettingsPage({ settings, setSettings, onRun, running, upstox, currentRunId, onOpenRun }) {
  const [storage, setStorage] = useState(null)
  const [runs, setRuns] = useState([])
  const [error, setError] = useState('')
  useEffect(() => {
    api.storageStatus().then(setStorage).catch(() => {})
    api.runs().then(setRuns).catch(() => {})
  }, [currentRunId])

  const open = async (id) => {
    setError('')
    try {
      onOpenRun(await api.runById(id))
      window.location.hash = '#/dashboard'
    } catch (e) {
      setError(e.message)
    }
  }

  return (
    <>
      <SettingsPanel values={settings} onChange={setSettings} onRun={onRun} running={running} />

      <section className="panel">
        <h2><LuDatabase aria-hidden /> Database <Info term="database" /></h2>
        {storage ? (
          <p className="muted small">
            SQLite file <code>{storage.path}</code> · {storage.size_mb} MB · {storage.runs} runs (keeps the last {storage.keep_runs || 'all'}) ·
            {' '}{storage.orders} orders · {storage.price_rows.toLocaleString('en-IN')} price rows · {storage.universe} stocks in the universe.
            Open it with any SQLite viewer (e.g. DB Browser for SQLite).
          </p>
        ) : <p className="muted">Checking…</p>}
        {error && <div className="alert neg">{error}</div>}
        <h3>Run history</h3>
        <DataTable
          rows={runs}
          maxRows={15}
          empty="No runs saved yet."
          isSelected={(r) => r.run_id === currentRunId}
          columns={[
            { key: 'run_id', label: '#' },
            { key: 'run_at', label: 'Run at', align: 'left', render: (r) => String(r.run_at).replace('T', ' ') },
            { key: 'data_source', label: 'Data' },
            { key: 'market_date', label: 'Market date' },
            { key: 'cagr_pct', label: <span>CAGR <Info term="cagr" /></span>, render: (r) => pct(r.cagr_pct) },
            { key: 'benchmark_cagr_pct', label: 'Buy & hold', render: (r) => pct(r.benchmark_cagr_pct) },
            { key: 'max_drawdown_pct', label: 'Max DD', render: (r) => pct(r.max_drawdown_pct) },
            { key: 'closed_trades', label: 'Trades' },
            { key: 'trust_score', label: 'Trust' },
            {
              key: 'open', label: '', sortValue: () => 0,
              render: (r) => (r.run_id === currentRunId ? <span className="badge">showing</span>
                : <button className="small-btn" onClick={() => open(r.run_id)}>Open</button>),
            },
          ]}
        />
      </section>

      <section className="panel">
        <h2>Upstox</h2>
        {upstox?.connected ? (
          <p><LuCircleCheck className="pos" aria-hidden /> Logged in as {upstox.user_name}. Tokens expire daily around 3:30 AM IST.</p>
        ) : (
          <p>
            {upstox?.error || 'Not logged in.'}{' '}
            <a className="btn" href={api.upstoxLoginUrl}><LuLogIn aria-hidden /> Connect Upstox</a>
          </p>
        )}
      </section>
    </>
  )
}
