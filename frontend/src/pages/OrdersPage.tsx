import { useEffect, useState } from 'react'
import type { OrderStage } from '@/constants'
import type { TrackedOrder } from '@/types/api'
import type { Tone } from '../components/badges'
import { toast } from '@/lib/toast'
import { LuCheck, LuRefreshCw, LuX } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { useBrokerGtt, useBrokerOrders, useTracker, useSyncMutation, useUpstoxStatus } from '../api/queries'
import StrategyBadge from '../components/StrategyBadge'
import { UpstoxError } from '../components/UpstoxConnect'
import { cn } from '@/lib/utils'
import DataTable from '../components/DataTable'
import { Term } from '../components/Info'
import Section from '../components/Section'
import Tabs from '../components/Tabs'
import { ToneBadge } from '../components/badges'
import { dateTime, num, pnlInr, tone } from '../format'

const BUCKET_TONE: Record<string, Tone> = { pending: 'warning', executed: 'success', rejected: 'danger', cancelled: 'muted' }
const LEG_TONE: Record<string, Tone> = { TRIGGERED: 'success', FAILED: 'danger' }

const STAGE: Record<OrderStage, { label: string; tone: Tone }> = {
  waiting: { label: 'Waiting for entry', tone: 'warning' },
  holding: { label: 'Holding', tone: 'success' },
  exiting: { label: 'Selling', tone: 'warning' },
  sent: { label: 'Sent', tone: 'warning' },
  filled: { label: 'Filled', tone: 'success' },
  closed: { label: 'Closed', tone: 'muted' },
  failed: { label: 'Failed', tone: 'danger' },
  cancelled: { label: 'Cancelled', tone: 'muted' },
  test: { label: 'Old test', tone: 'muted' },
}
/** Upstox errors arrive as raw JSON inside the text: show just their "message". */
export const readable = (text = '') => {
  const m = String(text).match(/"message"\s*:\s*"([^"]+)"/)
  return m ? m[1] : text
}

type Filter = 'active' | 'done' | 'failed' | 'all'
const GROUPS: Record<Exclude<Filter, 'all'>, OrderStage[]> = { active: ['waiting', 'holding', 'exiting', 'sent'], done: ['closed', 'filled'], failed: ['failed', 'cancelled'] }

/** Sent → Waiting → Bought → Closed, with the current step highlighted (or a red cross when it failed). */
function Stepper({ steps, done, failed }: { steps: string[]; done: number; failed: boolean }) {
  return (
    <ol className="flex items-start">
      {steps.map((label, i) => {
        const complete = i < done
        const current = i === done && !failed
        const broken = failed && i === done
        return (
          <li key={label} className="flex flex-1 flex-col items-center text-center last:flex-none sm:last:flex-1">
            <div className="flex w-full items-center">
              <div className={cn('h-0.5 flex-1', i === 0 ? 'invisible' : complete || current || broken ? 'bg-primary/60' : 'bg-border')} />
              <span className={cn('flex size-6 shrink-0 items-center justify-center rounded-full border text-[11px] font-medium',
                complete && 'border-primary bg-primary text-primary-foreground',
                current && 'border-primary text-primary ring-4 ring-primary/15',
                broken && 'border-destructive bg-destructive text-white',
                !complete && !current && !broken && 'text-muted-foreground')}>
                {complete ? <LuCheck className="size-3.5" /> : broken ? <LuX className="size-3.5" /> : i + 1}
              </span>
              <div className={cn('h-0.5 flex-1', i === steps.length - 1 ? 'invisible' : complete ? 'bg-primary/60' : 'bg-border')} />
            </div>
            <span className={cn('mt-1 px-1 text-[11px] leading-tight', complete || current ? 'text-foreground' : 'text-muted-foreground', broken && 'text-destructive')}>
              {label}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

function OrderCard({ o }: { o: TrackedOrder }) {
  const st = STAGE[o.stage] || { label: o.stage, tone: 'muted' as Tone }
  const buy = o.action === 'BUY'
  const pnl = o.position?.pnl
  return (
    <li className="space-y-3 rounded-xl border p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className={cn('text-sm font-semibold', buy ? 'text-success' : 'text-destructive')}>{o.action}</span>
            <span className="font-semibold">{o.symbol}</span>
            <span className="text-sm text-muted-foreground">× {o.qty}</span>
            <StrategyBadge id={o.strategy} />
            {o.mode === 'paper' && <ToneBadge tone="warning">PAPER</ToneBadge>}
          </div>
          <div className="mt-0.5 text-xs text-muted-foreground">
            {dateTime(o.time)}{o.price ? ` · at ${num(o.price)}` : ''}
            {o.stop_loss ? <> · SL <span className="text-destructive">{num(o.stop_loss)}</span></> : null}
            {o.target ? <> · target <span className="text-success">{num(o.target)}</span></> : null}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {pnl != null && <span className={cn('text-sm font-semibold tabular-nums', tone(pnl))}>{pnlInr(pnl)}</span>}
          <ToneBadge tone={st.tone}>{st.label}</ToneBadge>
        </div>
      </div>
      {o.stage !== 'test' && <Stepper steps={o.steps} done={o.done} failed={['failed', 'cancelled'].includes(o.stage)} />}
      <p className={cn('break-words text-xs', o.stage === 'failed' ? 'text-destructive' : 'text-muted-foreground')}>
        {readable(o.detail || "")}{o.synced_at ? ` · checked ${dateTime(o.synced_at)}` : ''}
      </p>
    </li>
  )
}

function Tracker() {
  const q = useTracker()
  const sync = useSyncMutation()
  const upstox = useUpstoxStatus().data
  const [filter, setFilter] = useState<Filter | null>(null)        // chosen once data arrives: "In progress" if anything is
  const [strategy, setStrategy] = useState<string>('all')
  useEffect(() => {
    if (q.data && filter === null) setFilter(q.data.counts.active ? 'active' : 'all')
  }, [q.data, filter])
  const all = q.data?.orders || []
  const strategies = [...new Set(all.map((o) => o.strategy))]
  const f: Filter = filter || 'active'
  const shown = all.filter((o) => (f === 'all' || GROUPS[f].includes(o.stage)) && (strategy === 'all' || o.strategy === strategy))

  const refresh = (quiet?: boolean) => sync.mutate(undefined, {
    onSuccess: (r) => !quiet && toast.success('Synced with Upstox', { description: `${r.checked} orders checked · ${r.updated} updated` }),
    onError: (e) => !quiet && toast.error('Sync failed', { description: e.message }),
  })
  // ask Upstox once when the page opens, then every minute while it stays open
  useEffect(() => {
    if (!upstox?.connected) return undefined
    refresh(true)
    const t = setInterval(() => refresh(true), 60_000)
    return () => clearInterval(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [upstox?.connected])

  const c = q.data?.counts
  return (
    <Section title="Orders placed from the app" description="Each order’s journey, checked against Upstox every minute while this page is open."
      actions={<Button variant="outline" size="sm" onClick={() => refresh(false)} disabled={sync.isPending || !upstox?.connected}>
        <LuRefreshCw className={sync.isPending ? 'animate-spin' : ''} /> <span className="hidden sm:inline">Sync now</span></Button>}>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Tabs<Filter> value={f} onChange={setFilter} items={[
          { id: 'active', label: 'In progress', count: c?.active },
          { id: 'done', label: 'Done', count: c?.closed },
          { id: 'failed', label: 'Failed', count: c?.failed },
          { id: 'all', label: 'All', count: c?.all },
        ]} />
        {strategies.length > 1 && (
          <Tabs value={strategy} onChange={setStrategy} items={[{ id: 'all', label: 'All systems' }, ...strategies.map((s) => ({ id: s, label: s.toUpperCase() }))]} />
        )}
      </div>
      {!upstox?.connected && upstox && <p className="mb-3 text-xs text-warning">Upstox isn’t connected — statuses are from the last sync.</p>}
      {q.error ? <p className="text-sm text-destructive">{q.error.message}</p>
        : shown.length ? <ul className="space-y-3">{shown.map((o) => <OrderCard key={o.id} o={o} />)}</ul>
          : <p className="py-8 text-center text-sm text-muted-foreground">{q.isLoading ? 'Loading…' : filter === 'active' ? 'Nothing in progress.' : 'No orders here.'}</p>}
    </Section>
  )
}

function UpstoxBook() {
  const book = useBrokerOrders()
  const [bucket, setBucket] = useState<string>('all')
  const orders = book.data || []
  const counts = orders.reduce<Record<string, number>>((a, o) => ({ ...a, [o.bucket]: (a[o.bucket] || 0) + 1 }), {})
  const shown = bucket === 'all' ? orders : orders.filter((o) => o.bucket === bucket)
  if (book.error) return <UpstoxError error={book.error} />
  return (
    <Section title="Today’s Upstox order book" info="Every order in your Upstox account today, from this app or anywhere else. Refreshes every 30 s.">
      <Tabs className="mb-3" value={bucket} onChange={setBucket} items={[
        { id: 'all', label: 'All', count: orders.length },
        { id: 'pending', label: 'Pending', count: counts.pending || 0 },
        { id: 'executed', label: 'Executed', count: counts.executed || 0 },
        { id: 'rejected', label: 'Rejected', count: counts.rejected || 0 },
        { id: 'cancelled', label: 'Cancelled', count: counts.cancelled || 0 },
      ]} />
      <DataTable rows={shown} empty={book.isLoading ? 'Loading…' : 'No orders today.'} columns={[
        { key: 'time', label: 'Time', align: 'left', render: (r) => dateTime(r.time) },
        { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <span className="font-medium">{r.symbol} {r.from_tool && <ToneBadge>app</ToneBadge>}</span> },
        { key: 'side', label: 'Side', render: (r) => <span className={r.side === 'BUY' ? 'text-success' : 'text-destructive'}>{r.side}</span> },
        { key: 'qty', label: 'Qty' }, { key: 'filled', label: 'Filled' },
        { key: 'order_type', label: 'Type' },
        { key: 'price', label: 'Price', render: (r) => num(r.price || r.trigger_price) },
        { key: 'avg_price', label: 'Avg fill', render: (r) => num(r.avg_price) },
        { key: 'status', label: 'Status', render: (r) => <ToneBadge tone={BUCKET_TONE[r.bucket]}>{r.status}</ToneBadge> },
        { key: 'message', label: 'Message', align: 'left', render: (r) => <span className="text-xs text-muted-foreground">{r.message}</span> },
      ]} />
    </Section>
  )
}

function GttTable() {
  const gtt = useBrokerGtt()
  if (gtt.error) return <UpstoxError error={gtt.error} />
  return (
    <Section title="GTT orders (stop-loss & target)" term="gtt">
      <DataTable rows={gtt.data || []} empty={gtt.isLoading ? 'Loading…' : 'No GTT orders.'} columns={[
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
      ]} />
    </Section>
  )
}

export default function OrdersPage() {
  const [tab, setTab] = useState<'tracker' | 'book' | 'gtt'>('tracker')
  return (
    <div className="space-y-4">
      <Tabs value={tab} onChange={setTab} items={[
        { id: 'tracker', label: 'Tracker' },
        { id: 'book', label: 'Upstox today' },
        { id: 'gtt', label: 'GTT' },
      ]} />
      {tab === 'tracker' && <Tracker />}
      {tab === 'book' && <UpstoxBook />}
      {tab === 'gtt' && <GttTable />}
    </div>
  )
}
