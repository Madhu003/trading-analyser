import { useState } from 'react'
import { LuRefreshCw } from 'react-icons/lu'
import { api } from '../api/client'
import BrokerBanner from '../components/BrokerBanner'
import DataTable from '../components/DataTable'
import Info, { Term } from '../components/Info'
import Tabs from '../components/Tabs'
import { useLoad } from '../hooks'
import { num } from '../format'

const BUCKET_CLS = { pending: 'warn', executed: 'pos', rejected: 'neg', cancelled: '' }
const LEG_CLS = { TRIGGERED: 'pos', CANCELLED: '', FAILED: 'neg', EXPIRED: '' }

export default function OrdersPage() {
  const overview = useLoad(() => api.broker.overview())
  const book = useLoad(() => api.broker.orders())
  const gtt = useLoad(() => api.broker.gtt())
  const ours = useLoad(() => api.orders())
  const [tab, setTab] = useState('book')
  const [bucket, setBucket] = useState('all')
  const [syncMsg, setSyncMsg] = useState('')

  const refresh = async () => {
    setSyncMsg('')
    try {
      const r = await api.broker.sync()
      setSyncMsg(`Synced ${r.checked} live orders with Upstox (${r.updated} updated).`)
    } catch (e) {
      setSyncMsg(`Sync failed: ${e.message}`)
    }
    overview.reload(); book.reload(); gtt.reload(); ours.reload()
  }

  const orders = book.data || []
  const counts = orders.reduce((a, o) => ({ ...a, [o.bucket]: (a[o.bucket] || 0) + 1 }), {})
  const shown = bucket === 'all' ? orders : orders.filter((o) => o.bucket === bucket)
  const activeGtt = (gtt.data || []).filter((g) => g.state === 'active').length

  return (
    <>
      <BrokerBanner overview={overview.data} error={overview.error} onRefresh={refresh} loading={book.loading} />
      {syncMsg && <div className="alert">{syncMsg}</div>}

      <Tabs value={tab} onChange={setTab} items={[
        { id: 'book', label: 'Upstox orders (today)', count: orders.length },
        { id: 'gtt', label: 'GTT: stop-loss & target', count: activeGtt },
        { id: 'log', label: 'Placed from this tool', count: ours.data?.orders?.length },
      ]} />

      {tab === 'book' && (
        <section className="panel">
          <h2>Today’s order book <Info text="Every order in your Upstox account today, from this tool or anywhere else. Pending = waiting at the exchange; executed = filled." /></h2>
          <Tabs value={bucket} onChange={setBucket} items={[
            { id: 'all', label: 'All', count: orders.length },
            { id: 'pending', label: 'Pending', count: counts.pending || 0 },
            { id: 'executed', label: 'Executed', count: counts.executed || 0 },
            { id: 'rejected', label: 'Rejected', count: counts.rejected || 0 },
            { id: 'cancelled', label: 'Cancelled', count: counts.cancelled || 0 },
          ]} />
          {book.error && <div className="alert neg">{book.error}</div>}
          <DataTable
            rows={shown}
            empty={book.loading ? 'Loading…' : 'No orders today.'}
            columns={[
              { key: 'time', label: 'Time', align: 'left', render: (r) => String(r.time || '').slice(0, 19) },
              { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <><strong>{r.symbol}</strong>{r.from_tool && <span className="badge">tool</span>}</> },
              { key: 'side', label: 'Side', render: (r) => <span className={r.side === 'BUY' ? 'pos' : 'neg'}>{r.side}</span> },
              { key: 'qty', label: 'Qty' },
              { key: 'filled', label: 'Filled' },
              { key: 'pending', label: 'Pending' },
              { key: 'order_type', label: 'Type' },
              { key: 'price', label: 'Price', render: (r) => num(r.price || r.trigger_price) },
              { key: 'avg_price', label: 'Avg fill', render: (r) => num(r.avg_price) },
              { key: 'status', label: 'Status', render: (r) => <span className={`badge ${BUCKET_CLS[r.bucket] || ''}`}>{r.status}</span> },
              { key: 'message', label: 'Message', align: 'left', render: (r) => <span className="small">{r.message}</span> },
              { key: 'order_id', label: 'Order ID', align: 'left', render: (r) => <code>{r.order_id}</code> },
            ]}
          />
        </section>
      )}

      {tab === 'gtt' && (
        <section className="panel">
          <h2>GTT orders <Info term="gtt" /></h2>
          {gtt.error && <div className="alert neg">{gtt.error}</div>}
          <DataTable
            rows={gtt.data || []}
            empty={gtt.loading ? 'Loading…' : 'No GTT orders.'}
            columns={[
              { key: 'created_at', label: 'Created', align: 'left', render: (r) => String(r.created_at || '').replace('T', ' ').slice(0, 16) },
              { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <strong>{r.symbol}</strong> },
              { key: 'qty', label: 'Qty' },
              { key: 'state', label: 'State', render: (r) => <span className={`badge ${r.state === 'active' ? 'pos' : r.state === 'failed' ? 'neg' : ''}`}>{r.state}</span> },
              {
                key: 'legs', label: <Term term="gtt">Legs</Term>, align: 'left', sortValue: () => 0,
                render: (r) => (
                  <div className="legs">
                    {r.legs.map((l) => (
                      <span key={l.strategy} className={`badge ${LEG_CLS[(l.status || '').toUpperCase()] || ''}`} title={l.message || ''}>
                        {l.strategy} {l.trigger_price ? `@ ${num(l.trigger_price)}` : ''} · {l.status || '—'}
                      </span>
                    ))}
                  </div>
                ),
              },
              { key: 'expires_at', label: 'Expires', render: (r) => String(r.expires_at || '').slice(0, 10) },
              { key: 'gtt_order_id', label: 'GTT ID', align: 'left', render: (r) => <code>{r.gtt_order_id}</code> },
            ]}
          />
        </section>
      )}

      {tab === 'log' && (
        <section className="panel">
          <div className="chart-head">
            <h2>Orders placed from this tool <Info term="database" /></h2>
            <button onClick={refresh}><LuRefreshCw aria-hidden /> Sync with Upstox</button>
          </div>
          <p className="muted small">“Broker status” is what Upstox reported for that order at the last sync.</p>
          {ours.error && <div className="alert neg">{ours.error}</div>}
          <DataTable
            rows={ours.data?.orders || []}
            maxRows={50}
            empty={ours.loading ? 'Loading…' : 'No orders yet.'}
            columns={[
              { key: 'time', label: 'Time', align: 'left', render: (r) => String(r.time).replace('T', ' ').slice(0, 19) },
              { key: 'mode', label: 'Mode', render: (r) => <span className={`badge ${r.mode === 'live' ? 'neg' : 'warn'}`}>{r.mode}</span> },
              { key: 'action', label: 'Side' },
              { key: 'symbol', label: 'Stock', align: 'left' },
              { key: 'qty', label: 'Qty' },
              { key: 'price', label: 'Price', render: (r) => num(r.price) },
              { key: 'stop_loss', label: 'SL', render: (r) => num(r.stop_loss) },
              { key: 'target', label: 'Target', render: (r) => num(r.target) },
              { key: 'status', label: 'Tool status', render: (r) => <span className={`badge ${r.status === 'FAILED' ? 'neg' : 'pos'}`}>{r.status}</span> },
              { key: 'broker_status', label: 'Broker status', align: 'left', render: (r) => <span className="small">{r.broker_status || 'not synced'}</span> },
              { key: 'message', label: 'Message', align: 'left', render: (r) => <span className="small">{r.message}</span> },
            ]}
          />
        </section>
      )}
    </>
  )
}
