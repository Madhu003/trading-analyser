import { useState } from 'react'
import { api } from '../api/client'
import BrokerBanner from '../components/BrokerBanner'
import DataTable from '../components/DataTable'
import Info, { Term } from '../components/Info'
import OrderDialog from '../components/OrderDialog'
import Tabs from '../components/Tabs'
import { useLoad } from '../hooks'
import { inr, num, pct, tone } from '../format'

export default function HoldingsPage() {
  const overview = useLoad(() => api.broker.overview())
  const holdings = useLoad(() => api.broker.holdings())
  const positions = useLoad(() => api.broker.positions())
  const trades = useLoad(() => api.broker.trades())
  const [tab, setTab] = useState('holdings')
  const [order, setOrder] = useState(null)

  const refresh = () => { overview.reload(); holdings.reload(); positions.reload(); trades.reload() }
  const hs = holdings.data || []
  const invested = hs.reduce((a, h) => a + (h.invested || 0), 0)
  const value = hs.reduce((a, h) => a + (h.value || 0), 0)

  const sellBtn = (symbol, qty) => (
    <button className="small-btn danger-outline" onClick={() => setOrder({ action: 'SELL', symbol, qty })}>Sell &amp; clear GTT</button>
  )

  return (
    <>
      <BrokerBanner overview={overview.data} error={overview.error} onRefresh={refresh} loading={holdings.loading} />

      <Tabs value={tab} onChange={setTab} items={[
        { id: 'holdings', label: 'Holdings', count: hs.length },
        { id: 'positions', label: 'Positions (today)', count: positions.data?.length },
        { id: 'trades', label: 'Trades (today)', count: trades.data?.length },
      ]} />

      {tab === 'holdings' && (
        <section className="panel">
          <h2>Upstox holdings <Info text="Delivery shares in your demat (settled + T1). Tagged “tool” when bought from this app, which also shows the stop-loss/target it placed." /></h2>
          {hs.length > 0 && (
            <p className="muted small">
              Invested {inr(invested)} · current value {inr(value)} ·{' '}
              <span className={tone(value - invested)}>P&amp;L {inr(value - invested)} ({pct(invested ? (value / invested - 1) * 100 : 0)})</span>
            </p>
          )}
          {holdings.error && <div className="alert neg">{holdings.error}</div>}
          <DataTable
            rows={hs}
            empty={holdings.loading ? 'Loading…' : 'No holdings.'}
            columns={[
              {
                key: 'symbol', label: 'Stock', align: 'left',
                render: (r) => (
                  <div>
                    <strong>{r.symbol}</strong>{r.from_tool && <span className="badge pos">tool</span>}
                    {r.nifty100 && <span className="badge">NIFTY 100</span>}
                    <div className="sub">{r.name}</div>
                  </div>
                ),
              },
              { key: 'qty', label: 'Qty', render: (r) => <>{r.qty}{r.t1_qty ? <span className="sub"> ({r.t1_qty} T1)</span> : ''}</> },
              { key: 'avg_price', label: 'Avg price', render: (r) => num(r.avg_price) },
              { key: 'last_price', label: <Term term="cmp">LTP</Term>, render: (r) => num(r.last_price) },
              { key: 'invested', label: 'Invested', render: (r) => inr(r.invested) },
              { key: 'value', label: 'Value', render: (r) => inr(r.value) },
              { key: 'pnl', label: 'P&L', render: (r) => <span className={tone(r.pnl)}>{inr(r.pnl)}</span> },
              { key: 'pnl_pct', label: 'P&L %', render: (r) => <span className={tone(r.pnl_pct)}>{pct(r.pnl_pct)}</span> },
              { key: 'day_change_pct', label: 'Day', render: (r) => <span className={tone(r.day_change_pct)}>{pct(r.day_change_pct)}</span> },
              { key: 'stop_loss', label: <Term term="stop_loss">StopLoss</Term>, render: (r) => num(r.stop_loss) },
              { key: 'target', label: <Term term="target">Target</Term>, render: (r) => num(r.target) },
              { key: 'sell', label: <Term term="clear">Order</Term>, sortValue: () => 0, render: (r) => (r.nifty100 ? sellBtn(r.symbol, r.qty) : <span className="sub">not NIFTY 100</span>) },
            ]}
          />
        </section>
      )}

      {tab === 'positions' && (
        <section className="panel">
          <h2>Today’s positions <Info text="Shares bought or sold today. Delivery buys move to Holdings after settlement." /></h2>
          {positions.error && <div className="alert neg">{positions.error}</div>}
          <DataTable
            rows={positions.data || []}
            empty={positions.loading ? 'Loading…' : 'No positions today.'}
            columns={[
              { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <strong>{r.symbol}</strong> },
              { key: 'product', label: 'Product' },
              { key: 'qty', label: 'Net qty' },
              { key: 'buy_qty', label: 'Bought' },
              { key: 'sell_qty', label: 'Sold' },
              { key: 'avg_price', label: 'Avg price', render: (r) => num(r.avg_price) },
              { key: 'last_price', label: 'LTP', render: (r) => num(r.last_price) },
              { key: 'realised', label: 'Realised', render: (r) => <span className={tone(r.realised)}>{inr(r.realised)}</span> },
              { key: 'unrealised', label: 'Unrealised', render: (r) => <span className={tone(r.unrealised)}>{inr(r.unrealised)}</span> },
            ]}
          />
        </section>
      )}

      {tab === 'trades' && (
        <section className="panel">
          <h2>Today’s trades <Info text="Actual fills at the exchange today (one order can fill in several trades)." /></h2>
          {trades.error && <div className="alert neg">{trades.error}</div>}
          <DataTable
            rows={trades.data || []}
            empty={trades.loading ? 'Loading…' : 'No trades today.'}
            columns={[
              { key: 'time', label: 'Time', align: 'left' },
              { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <strong>{r.symbol}</strong> },
              { key: 'side', label: 'Side', render: (r) => <span className={r.side === 'BUY' ? 'pos' : 'neg'}>{r.side}</span> },
              { key: 'qty', label: 'Qty' },
              { key: 'price', label: 'Price', render: (r) => num(r.price) },
              { key: 'order_id', label: 'Order ID', align: 'left', render: (r) => <code>{r.order_id}</code> },
            ]}
          />
        </section>
      )}

      {order && <OrderDialog order={order} onClose={() => setOrder(null)} onDone={refresh} />}
    </>
  )
}
