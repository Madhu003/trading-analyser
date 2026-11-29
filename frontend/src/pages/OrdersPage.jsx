import { useState } from 'react'
import { toast } from 'sonner'
import { LuRefreshCw } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { useBrokerGtt, useBrokerOrders, useBrokerOverview, useOrderLog, useSyncMutation } from '../api/queries'
import BrokerBanner from '../components/BrokerBanner'
import DataTable from '../components/DataTable'
import { Term } from '../components/Info'
import Section from '../components/Section'
import Tabs from '../components/Tabs'
import { ToneBadge } from '../components/badges'
import { dateTime, num } from '../format'

const BUCKET_TONE = { pending: 'warning', executed: 'success', rejected: 'danger', cancelled: 'muted' }
const LEG_TONE = { TRIGGERED: 'success', FAILED: 'danger' }

export default function OrdersPage() {
  const overview = useBrokerOverview()
  const book = useBrokerOrders()
  const gtt = useBrokerGtt()
  const log = useOrderLog()
  const sync = useSyncMutation()
  const [tab, setTab] = useState('book')
  const [bucket, setBucket] = useState('all')

  const refresh = () => sync.mutate(undefined, {
    onSuccess: (r) => toast.success('Synced with Upstox', { description: `${r.checked} orders checked · ${r.updated} updated` }),
    onError: (e) => toast.error('Sync failed', { description: e.message }),
  })
  const orders = book.data || []
  const counts = orders.reduce((a, o) => ({ ...a, [o.bucket]: (a[o.bucket] || 0) + 1 }), {})
  const shown = bucket === 'all' ? orders : orders.filter((o) => o.bucket === bucket)

  return (
    <div className="space-y-4">
      <BrokerBanner query={overview} onRefresh={refresh} refreshing={sync.isPending || book.isFetching} />
      <Tabs value={tab} onChange={setTab} items={[
        { id: 'book', label: 'Upstox orders today', count: orders.length },
        { id: 'gtt', label: 'GTT: stop-loss & target', count: (gtt.data || []).filter((g) => g.state === 'active').length },
        { id: 'log', label: 'Placed from this tool', count: log.data?.orders?.length },
      ]} />

      {tab === 'book' && (
        <Section title="Today’s order book" info="Every order in your Upstox account today, from this tool or anywhere else. Refreshes every 30 s.">
          <Tabs className="mb-3" value={bucket} onChange={setBucket} items={[
            { id: 'all', label: 'All', count: orders.length },
            { id: 'pending', label: 'Pending', count: counts.pending || 0 },
            { id: 'executed', label: 'Executed', count: counts.executed || 0 },
            { id: 'rejected', label: 'Rejected', count: counts.rejected || 0 },
            { id: 'cancelled', label: 'Cancelled', count: counts.cancelled || 0 },
          ]} />
          <DataTable rows={shown} empty={book.isLoading ? 'Loading…' : book.error ? book.error.message : 'No orders today.'} columns={[
            { key: 'time', label: 'Time', align: 'left', render: (r) => dateTime(r.time) },
            { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <span className="font-medium">{r.symbol} {r.from_tool && <ToneBadge>tool</ToneBadge>}</span> },
            { key: 'side', label: 'Side', render: (r) => <span className={r.side === 'BUY' ? 'text-success' : 'text-destructive'}>{r.side}</span> },
            { key: 'qty', label: 'Qty' }, { key: 'filled', label: 'Filled' }, { key: 'pending', label: 'Pending' },
            { key: 'order_type', label: 'Type' },
            { key: 'price', label: 'Price', render: (r) => num(r.price || r.trigger_price) },
            { key: 'avg_price', label: 'Avg fill', render: (r) => num(r.avg_price) },
            { key: 'status', label: 'Status', render: (r) => <ToneBadge tone={BUCKET_TONE[r.bucket]}>{r.status}</ToneBadge> },
            { key: 'message', label: 'Message', align: 'left', render: (r) => <span className="text-xs text-muted-foreground">{r.message}</span> },
          ]} />
        </Section>
      )}

      {tab === 'gtt' && (
        <Section title="GTT orders" term="gtt">
          <DataTable rows={gtt.data || []} empty={gtt.isLoading ? 'Loading…' : gtt.error ? gtt.error.message : 'No GTT orders.'} columns={[
            { key: 'created_at', label: 'Created', align: 'left', render: (r) => dateTime(r.created_at) },
            { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <span className="font-medium">{r.symbol}</span> },
            { key: 'qty', label: 'Qty' },
            { key: 'state', label: 'State', render: (r) => <ToneBadge tone={r.state === 'active' ? 'success' : r.state === 'failed' ? 'danger' : 'muted'}>{r.state}</ToneBadge> },
            {
              key: 'legs', label: <Term term="gtt">Legs</Term>, align: 'left', sortable: false,
              render: (r) => (
                <div className="flex flex-wrap gap-1">
                  {r.legs.map((l) => (
                    <ToneBadge key={l.strategy} tone={LEG_TONE[(l.status || '').toUpperCase()] || 'muted'} title={l.message || ''}>
                      {l.strategy}{l.trigger_price ? ` @ ${num(l.trigger_price)}` : ''} · {l.status || '—'}
                    </ToneBadge>
                  ))}
                </div>
              ),
            },
            { key: 'expires_at', label: 'Expires', render: (r) => String(r.expires_at || '').slice(0, 10) },
            { key: 'gtt_order_id', label: 'GTT ID', align: 'left', render: (r) => <code className="text-xs">{r.gtt_order_id}</code> },
          ]} />
        </Section>
      )}

      {tab === 'log' && (
        <Section title="Orders placed from this tool" term="database"
          description="“Broker status” is what Upstox reported for that order at the last sync."
          actions={<Button variant="outline" size="sm" onClick={refresh} disabled={sync.isPending}><LuRefreshCw className={sync.isPending ? 'animate-spin' : ''} /> Sync with Upstox</Button>}>
          <DataTable rows={log.data?.orders || []} empty={log.isLoading ? 'Loading…' : 'No orders yet.'} columns={[
            { key: 'time', label: 'Time', align: 'left', render: (r) => dateTime(r.time) },
            { key: 'action', label: 'Side', render: (r) => <span className={r.action === 'BUY' ? 'text-success' : 'text-destructive'}>{r.action}</span> },
            { key: 'symbol', label: 'Stock', align: 'left' },
            { key: 'qty', label: 'Qty' },
            { key: 'price', label: 'Price', render: (r) => num(r.price) },
            { key: 'stop_loss', label: 'SL', render: (r) => num(r.stop_loss) },
            { key: 'target', label: 'Target', render: (r) => num(r.target) },
            { key: 'status', label: 'Tool status', render: (r) => <ToneBadge tone={r.status === 'FAILED' ? 'danger' : r.mode === 'paper' ? 'muted' : 'success'}>{r.mode === 'paper' ? 'old test' : r.status}</ToneBadge> },
            { key: 'broker_status', label: 'Broker status', align: 'left', render: (r) => <span className="text-xs text-muted-foreground">{r.broker_status || 'not synced'}</span> },
            { key: 'message', label: 'Message', align: 'left', render: (r) => <span className="text-xs text-muted-foreground">{r.message}</span> },
          ]} />
        </Section>
      )}
    </div>
  )
}
