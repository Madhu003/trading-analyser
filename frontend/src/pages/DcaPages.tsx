import { useState } from 'react'
import { LuLoaderCircle, LuPlay } from 'react-icons/lu'
import { useMutation } from '@tanstack/react-query'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { api } from '../api/client'
import { useDca } from '../api/queries'
import CryptoDca from '../components/CryptoDca'
import DataTable from '../components/DataTable'
import Section from '../components/Section'
import { inr, pct, pnlInr, tone } from '../format'

const coin = (s: string) => s.replace(/USDT$/, '')

export function DcaDashboard() {
  return <CryptoDca open />
}

/** What the saved plan would have done over the past, next to one lump sum on day one. */
export function DcaBacktest() {
  const plan = useDca().data?.config
  const [days, setDays] = useState(730)
  const bt = useMutation({ mutationFn: () => api.crypto.dca.backtest({ ...(plan || {}), days }) })
  const rows = Object.entries(bt.data?.symbols || {}).map(([symbol, r]) => ({ symbol, ...r }))
  return (
    <div className="space-y-4">
      <Section title="DCA backtest" description="Your plan’s coins, amount and schedule, on Mudrex’s public candles (the buy-day candle’s price).">
        <div className="flex flex-wrap items-end gap-3">
          <Select value={String(days)} onValueChange={(v) => setDays(Number(v))}>
            <SelectTrigger className="h-9 w-36"><SelectValue /></SelectTrigger>
            <SelectContent>{[180, 365, 730, 1095].map((d) => <SelectItem key={d} value={String(d)}>{d} days</SelectItem>)}</SelectContent>
          </Select>
          <Button onClick={() => bt.mutate()} disabled={bt.isPending || !plan}>{bt.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Run backtest</Button>
        </div>
        {bt.error && <p className="mt-3 text-sm text-destructive">{bt.error.message}</p>}
      </Section>
      {rows.length > 0 && (
        <Section title="Result" description="“Lump sum” = the same coin bought once on the first day. DCA lowers the worst moment but can finish behind or ahead of it.">
          <DataTable rows={rows} empty="" columns={[
            { key: 'symbol', label: 'Coin', align: 'left', render: (r) => <span className="font-medium">{coin(r.symbol)}</span> },
            { key: 'buys', label: 'Buys' }, { key: 'invested', label: 'Invested', render: (r) => inr(r.invested) },
            { key: 'value', label: 'Value now', render: (r) => inr(r.value) },
            { key: 'pnl', label: 'P&L', render: (r) => <span className={tone(r.pnl)}>{pnlInr(r.pnl)} ({pct(r.pnl_pct)})</span> },
            { key: 'lump_sum_pct', label: 'Lump sum', render: (r) => <span className={tone(r.lump_sum_pct)}>{pct(r.lump_sum_pct)}</span> },
            { key: 'worst_pct', label: 'Worst point', render: (r) => <span className="text-destructive">{pct(r.worst_pct)}</span> },
          ]} />
        </Section>
      )}
    </div>
  )
}

export function DcaRules() {
  const rules: [string, string][] = [
    ['What', 'Buys the same ₹ amount of each chosen coin on a fixed schedule, whatever the price. No signals, no leverage, no stop-loss.'],
    ['Why it is the safest plan', 'You never put everything in at the top, and a falling market buys more units. The risk is that you hold coins that stay down for years.'],
    ['What this app does', 'Records each scheduled buy at the live Mudrex price, tracks units, average cost, value and profit, and sends a notification on buy day.'],
    ['What it does not do', 'It places no order. Mudrex’s API can’t buy coins directly, so buy the same amount in Mudrex Spot to really hold them.'],
    ['Safe defaults', '₹500 of BTC and ETH every Monday at 10:00 IST, stopping at a ₹50,000 total. Off until you turn it on.'],
  ]
  return (
    <div className="space-y-4">
      <Section title="How DCA works here">
        <dl className="grid gap-3 sm:grid-cols-2">
          {rules.map(([k, v]) => <div key={k} className="rounded-lg border bg-muted/30 p-3"><dt className="text-sm font-medium">{k}</dt><dd className="text-sm text-muted-foreground">{v}</dd></div>)}
        </dl>
        <Alert className="mt-4"><AlertTitle>Past results</AlertTitle><AlertDescription>Run the backtest: over some periods DCA finished behind a lump sum, over others ahead. It is a way to lower timing risk, not a way to guarantee profit.</AlertDescription></Alert>
      </Section>
    </div>
  )
}

/** Home card summary. */
export function DcaSummary() {
  const d = useDca().data
  if (!d) return null
  return (
    <div className="space-y-1 text-sm">
      <p>{d.config.enabled ? <b>On · {inr(d.config.amount_inr)} {d.config.frequency}</b> : <span className="text-muted-foreground">Plan is off</span>}</p>
      <p className="text-muted-foreground">Invested {inr(d.holdings.invested)}{d.holdings.pnl != null && <> · <span className={tone(d.holdings.pnl)}>{pnlInr(d.holdings.pnl)}</span></>}</p>
    </div>
  )
}
