import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import DataTable from '../components/DataTable'
import Info, { Term } from '../components/Info'
import OrderDialog from '../components/OrderDialog'
import { inr, num } from '../format'

export default function OrdersPage() {
  const [positions, setPositions] = useState(null)
  const [log, setLog] = useState(null)
  const [error, setError] = useState('')
  const [order, setOrder] = useState(null)

  const refresh = useCallback(() => {
    setError('')
    api.positions().then(setPositions).catch((e) => setError(e.message))
    api.orders().then(setLog).catch((e) => setError(e.message))
  }, [])
  useEffect(refresh, [refresh])

  const mode = log?.mode || positions?.mode
  const lim = log?.limits

  return (
    <>
      <section className={`panel mode-banner ${mode === 'live' ? 'live' : ''}`}>
        <h2>
          Trading mode: {mode === 'live' ? 'LIVE (real Upstox orders)' : 'PAPER (simulated)'} <Info term={mode === 'live' ? 'live' : 'paper'} />
        </h2>
        <p className="muted small">
          Orders are never placed automatically — every buy and sell opens a confirmation with all the details first.
          Change the mode and limits only in <code>backend/config.yaml</code>.
          {lim && <> Limits: max ₹{lim.max_order_value.toLocaleString('en-IN')} per order · {lim.max_orders_per_day} orders/day ·
            {' '}{lim.max_open_positions} positions · price may move ≤{lim.price_tolerance_pct}% · no repeat within {lim.duplicate_window_min} min.</>}
          <Info term="guardrails" />
        </p>
        {log && !log.saved_to_sheet && <div className="alert warn">Google Sheet not connected — the order log is kept in memory and lost when the server restarts.</div>}
      </section>

      {error && <div className="alert neg">{error}</div>}

      <section className="panel">
        <div className="chart-head">
          <h2>Positions</h2>
          <button onClick={refresh}>Refresh</button>
        </div>
        <DataTable
          rows={positions?.positions || []}
          empty={positions ? 'No open positions.' : 'Loading…'}
          columns={[
            { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <strong>{r.symbol}</strong> },
            { key: 'qty', label: 'Qty' },
            { key: 'avg_price', label: 'Avg price', render: (r) => num(r.avg_price) },
            { key: 'last_price', label: <Term term="cmp">LTP</Term>, render: (r) => num(r.last_price) },
            { key: 'pnl', label: 'P&L', render: (r) => (r.pnl == null ? '—' : <span className={r.pnl >= 0 ? 'pos' : 'neg'}>{inr(r.pnl)}</span>) },
            { key: 'stop_loss', label: <Term term="stop_loss">StopLoss</Term>, render: (r) => num(r.stop_loss) },
            { key: 'target', label: <Term term="target">Target</Term>, render: (r) => num(r.target) },
            { key: 'gtt_id', label: <Term term="gtt">GTT</Term>, align: 'left', render: (r) => <code className="small">{r.gtt_id || '—'}</code> },
            {
              key: 'sell', label: <Term term="clear">Order</Term>, sortValue: () => 0,
              render: (r) => (
                <button className="small-btn danger-outline" onClick={() => setOrder({ action: 'SELL', symbol: r.symbol, qty: r.qty })}>
                  Sell &amp; clear GTT
                </button>
              ),
            },
          ]}
        />
      </section>

      <section className="panel">
        <h2>Order log <Info term="sheet_db" /></h2>
        <DataTable
          rows={log?.orders || []}
          maxRows={50}
          empty={log ? 'No orders yet.' : 'Loading…'}
          columns={[
            { key: 'time', label: 'Time', align: 'left', render: (r) => String(r.time).replace('T', ' ').slice(0, 19) },
            { key: 'mode', label: 'Mode', render: (r) => <span className={`badge ${r.mode === 'live' ? 'neg' : 'warn'}`}>{r.mode}</span> },
            { key: 'action', label: 'Side' },
            { key: 'symbol', label: 'Stock', align: 'left' },
            { key: 'qty', label: 'Qty' },
            { key: 'price', label: 'Price', render: (r) => num(r.price) },
            { key: 'stop_loss', label: 'SL', render: (r) => num(r.stop_loss) },
            { key: 'target', label: 'Target', render: (r) => num(r.target) },
            { key: 'status', label: 'Status', render: (r) => <span className={`badge ${r.status === 'FAILED' ? 'neg' : 'pos'}`}>{r.status}</span> },
            { key: 'message', label: 'Message', align: 'left', render: (r) => <span className="small">{r.message}</span> },
          ]}
        />
      </section>

      {order && <OrderDialog order={order} onClose={() => setOrder(null)} onDone={refresh} />}
    </>
  )
}
