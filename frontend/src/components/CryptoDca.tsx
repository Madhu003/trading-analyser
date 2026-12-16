import { useState } from 'react'
import { LuLoaderCircle, LuPlay, LuRotateCcw } from 'react-icons/lu'
import type { DcaConfig } from '@/types/api'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { toast } from '@/lib/toast'
import { useDca, useDcaActions } from '../api/queries'
import DataTable from './DataTable'
import Section from './Section'
import Stat from './Stat'
import { inr, istShort, num, pct, pnlInr, price, tone } from '../format'

const COINS = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'XRPUSDT', 'BNBUSDT']
const coin = (s: string) => s.replace(/USDT$/, '')

/** DCA: buy a fixed ₹ amount of each coin on a schedule. A tracked plan — nothing is sent to Mudrex. */
export default function CryptoDca({ open = false }: { open?: boolean }) {
  const q = useDca()
  const { configure, run, reset } = useDcaActions()
  const [draft, setDraft] = useState<Partial<DcaConfig>>({})
  const d = q.data
  if (!d) return <Section title="DCA (buy a fixed amount on a schedule)" defaultOpen={open}><p className="text-sm text-muted-foreground">{q.error?.message || 'Loading…'}</p></Section>
  const c = { ...d.config, ...draft }
  const dirty = Object.keys(draft).length > 0
  const set = (p: Partial<DcaConfig>) => setDraft((x) => ({ ...x, ...p }))
  const save = (extra: Partial<DcaConfig> = {}) => configure.mutate({ ...draft, ...extra }, {
    onSuccess: () => { setDraft({}); toast.success('DCA plan saved') }, onError: (e) => toast.error('Couldn’t save', { description: e.message }),
  })
  const h = d.holdings
  return (
    <Section title="DCA — buy a fixed amount on a schedule" defaultOpen={open}
      description="The lowest-risk plan: the same ₹ amount of each coin every week, whatever the price. Tracked here at live Mudrex prices.">
      <div className="space-y-4">
        <Alert><AlertDescription>
          Mudrex’s API can’t buy coins directly, so nothing is ordered for you. Each buy day the app <b>records</b> the purchase at the live price
          and sends a notification; make the same purchase in Mudrex Spot to hold the coins for real.
        </AlertDescription></Alert>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat label="Invested" value={inr(h.invested)} note={`${h.rows.reduce((a, r) => a + r.buys, 0)} buys`} />
          <Stat label="Value now" value={h.value == null ? '—' : inr(h.value)} note="live prices" />
          <Stat label="Profit / loss" value={h.pnl == null ? '—' : pnlInr(h.pnl)} valueClass={tone(h.pnl)} note={h.pnl != null && h.invested ? pct((h.pnl / h.invested) * 100) : undefined} />
          <Stat label="Next buy" value={d.next_due ? istShort(d.next_due) : c.enabled ? '—' : 'Off'} note={c.enabled ? 'IST' : 'turn the plan on below'} />
        </div>

        <div className="grid gap-3 rounded-lg border p-3">
          <label className="flex items-center gap-2 text-sm"><Checkbox checked={c.enabled} onCheckedChange={(v) => set({ enabled: !!v })} /> Plan is on</label>
          <div className="flex flex-wrap gap-2">
            {COINS.map((s) => {
              const on = c.symbols.includes(s)
              return <Button key={s} size="sm" variant={on ? 'default' : 'outline'}
                onClick={() => set({ symbols: on ? c.symbols.filter((x) => x !== s) : [...c.symbols, s] })}>{coin(s)}</Button>
            })}
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <label className="grid gap-1 text-xs text-muted-foreground">Each buy, per coin (₹)
              <Input type="number" inputMode="decimal" min={100} step={100} className="h-9" value={c.amount_inr} onChange={(e) => set({ amount_inr: Number(e.target.value) })} /></label>
            <label className="grid gap-1 text-xs text-muted-foreground">How often
              <Select value={c.frequency} onValueChange={(v) => set({ frequency: v as 'daily' | 'weekly' })}>
                <SelectTrigger className="h-9 w-full"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="weekly">Weekly</SelectItem><SelectItem value="daily">Daily</SelectItem></SelectContent>
              </Select></label>
            {c.frequency === 'weekly' && (
              <label className="grid gap-1 text-xs text-muted-foreground">Day
                <Select value={String(c.weekday)} onValueChange={(v) => set({ weekday: Number(v) })}>
                  <SelectTrigger className="h-9 w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>{d.weekdays.map((w, i) => <SelectItem key={w} value={String(i)}>{w}</SelectItem>)}</SelectContent>
                </Select></label>
            )}
            <label className="grid gap-1 text-xs text-muted-foreground">Time (IST hour)
              <Input type="number" min={0} max={23} className="h-9" value={c.hour} onChange={(e) => set({ hour: Number(e.target.value) })} /></label>
            <label className="grid gap-1 text-xs text-muted-foreground">Stop after a total of (₹)
              <Input type="number" inputMode="decimal" min={100} step={1000} className="h-9" value={c.max_total_inr} onChange={(e) => set({ max_total_inr: Number(e.target.value) })} /></label>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={() => save()} disabled={!dirty || configure.isPending}>{configure.isPending && <LuLoaderCircle className="animate-spin" />} Save plan</Button>
            <Button size="sm" variant="outline" disabled={run.isPending || !d.config.symbols.length || dirty}
              onClick={() => run.mutate(undefined, { onSuccess: (r) => toast.success('Recorded', { description: (r.made || []).join(' · ') }), onError: (e) => toast.error('Failed', { description: e.message }) })}>
              {run.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Record a buy now</Button>
            <Button size="sm" variant="ghost" className="text-destructive" disabled={!d.buys.length || reset.isPending} onClick={() => window.confirm('Forget every recorded DCA buy?') && reset.mutate()}>
              <LuRotateCcw /> Reset history</Button>
          </div>
        </div>

        <DataTable rows={h.rows} empty="No buys yet." columns={[
          { key: 'symbol', label: 'Coin', align: 'left', render: (r) => <span className="font-medium">{coin(r.symbol)}</span> },
          { key: 'qty', label: 'Units', render: (r) => num(r.qty) }, { key: 'invested', label: 'Invested', render: (r) => inr(r.invested) },
          { key: 'avg_cost', label: 'Avg cost (USDT)', render: (r) => (r.avg_cost == null ? '—' : price(r.avg_cost)) },
          { key: 'price', label: 'Price (USDT)', render: (r) => (r.price == null ? '—' : price(r.price)) },
          { key: 'value', label: 'Value', render: (r) => (r.value == null ? '—' : inr(r.value)) },
          { key: 'pnl', label: 'P&L', render: (r) => (r.pnl == null ? '—' : <span className={tone(r.pnl)}>{pnlInr(r.pnl)} ({pct(r.pnl_pct)})</span>) },
        ]} />
        {d.buys.length > 0 && (
          <DataTable rows={d.buys} pageSize={10} empty="" columns={[
            { key: 'time', label: 'When (IST)', align: 'left', render: (r) => istShort(r.time) },
            { key: 'symbol', label: 'Coin', align: 'left', render: (r) => coin(r.symbol) },
            { key: 'inr', label: 'Amount', render: (r) => inr(r.inr) }, { key: 'price', label: 'Price (USDT)', render: (r) => price(r.price) },
            { key: 'qty', label: 'Units', render: (r) => num(r.qty) },
          ]} />
        )}
      </div>
    </Section>
  )
}
