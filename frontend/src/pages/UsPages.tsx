/**
 * US stocks on Upstox: four long-only systems, paper money by default.
 *   Dashboard   market + data health, one card per system (start / stop / what would it do now), positions, orders, activity, paper account
 *   Backtest    a system on past daily data
 *   Rules       the four systems in plain words, Upstox's US rules, the safety caps
 * Prices, positions and P&L are always live (never cached offline). US market times are shown as ET.
 */
import { useEffect, useMemo, useState } from 'react'
import { LuBan, LuCircleCheck, LuLoaderCircle, LuPlay, LuRefreshCw, LuSearch, LuSquare, LuTriangleAlert } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useUs, useUsActions, useUsSystem } from '@/api/queries'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'
import type { EquityPoint, UsOrder, UsOverview, UsPreview, UsScan, UsSystem } from '@/types/api'
import EquityChart from '../charts/EquityChart'
import { ActivityFeed, feedFromText } from '../components/ActivityFeed'
import { ToneBadge } from '../components/badges'
import DataTable from '../components/DataTable'
import LiveBadge from '../components/LiveBadge'
import Section from '../components/Section'
import Stat from '../components/Stat'
import { TradeList, type TradeRow } from '../components/TradeList'
import { etStamp, num, pct, pnlUsd, tone, usd } from '../format'

const KIND_LABEL: Record<string, string> = { swing: 'Swing', rotation: 'Rotation', intraday: 'Intraday', meanrev: 'Mean reversion' }
const FALLBACK_CAPITAL = 1000

const Loading = () => <div className="flex justify-center p-10 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>
const label = (k: string) => k.replace(/_/g, ' ').replace(/\busd\b/i, '$').replace(/\bpct\b/i, '%')
/** Number settings the form can edit (capital is its own field; lists and flags stay on the server). */
const numericKeys = (s: UsSystem): string[] =>
  Object.keys({ ...s.defaults, ...s.config }).filter((k) => k !== 'capital_usd' && typeof (s.config[k] ?? s.defaults[k]) === 'number').slice(0, 6)
const capitalOf = (s: UsSystem): number => Number(s.config.capital_usd ?? s.defaults.capital_usd ?? FALLBACK_CAPITAL)

// ────────────────────────────────────────────────────────────── start dialog
/** Preview -> confirm. A live start needs the tick box AND typing START, and names the capital cap. */
export function UsStartDialog({ system, pv, capital, onClose, onRecheck }: {
  system: UsSystem; pv: UsPreview; capital: number; onClose: () => void; onRecheck: () => void
}) {
  const { start } = useUsActions()
  const [ack, setAck] = useState(false)
  const [typed, setTyped] = useState('')
  const [left, setLeft] = useState(pv.expires_in || 0)
  const live = pv.mode === 'live'
  useEffect(() => { setLeft(pv.expires_in || 0); setAck(false); setTyped('') }, [pv])
  useEffect(() => {
    if (!left) return undefined
    const t = setTimeout(() => setLeft((v) => v - 1), 1000)
    return () => clearTimeout(t)
  }, [left])
  const can = !!pv.confirm_token && ack && left > 0 && !start.isPending && (!live || typed.trim().toUpperCase() === 'START')
  const go = () => pv.confirm_token && start.mutate({ id: system.id, token: pv.confirm_token }, {
    onSuccess: () => { toast.success(`${system.label} started${live ? '' : ' (paper)'}`); onClose() },
    onError: (e) => toast.error('Couldn’t start', { description: e.message }),
  })
  return (
    <Dialog open onOpenChange={(o) => !o && !start.isPending && onClose()}>
      <DialogContent className="max-h-[92svh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">Start {system.label}
            {live ? <ToneBadge tone="danger">REAL MONEY</ToneBadge> : <ToneBadge tone="warning">paper</ToneBadge>}</DialogTitle>
          <DialogDescription>
            {live ? 'Once started it places real US stock orders on Upstox by itself, without asking again.'
              : 'Paper: every order is simulated in the app’s virtual account. Nothing is sent to Upstox.'}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          {live && <Alert variant="destructive"><AlertTitle>REAL MONEY</AlertTitle>
            <AlertDescription>This system can spend up to <b>{usd(capital)}</b> of your real Upstox US balance (the capital cap). It buys and sells by itself.</AlertDescription></Alert>}
          <ol className="ml-5 list-decimal space-y-1 text-sm">{pv.steps.map((s) => <li key={s}>{s}</li>)}</ol>
          <ul className="space-y-1.5 text-sm">
            {pv.checks.map((c) => {
              const Icon = c.ok ? LuCircleCheck : c.blocking ? LuBan : LuTriangleAlert
              return (
                <li key={c.check} className="flex gap-2">
                  <Icon className={cn('mt-0.5 size-4 shrink-0', c.ok ? 'text-success' : c.blocking ? 'text-destructive' : 'text-warning')} />
                  <span><b>{c.check}</b> <span className="text-muted-foreground">— {c.detail}</span></span>
                </li>
              )
            })}
          </ul>
          {!!pv.blocked_by.length && <Alert variant="destructive"><AlertTitle>Can’t start</AlertTitle><AlertDescription>Fix: {pv.blocked_by.join(', ')}</AlertDescription></Alert>}
          {pv.confirm_token && (
            <div className={cn('space-y-3 rounded-lg border p-3 text-sm', live ? 'border-destructive/40 bg-destructive/5' : 'border-warning/40 bg-warning/5')}>
              <label className="flex items-start gap-2">
                <Checkbox checked={ack} onCheckedChange={(v) => setAck(!!v)} className="mt-0.5" />
                <span>I understand this system will <b>buy and sell US stocks by itself</b> with {live ? <b>my real money</b> : 'virtual money'}, using at most {usd(capital)}, and that I can stop it at any time.</span>
              </label>
              {live && (
                <div className="grid gap-1">
                  <Label htmlFor="us-start-word" className="text-xs text-muted-foreground">Type <b className="text-foreground">START</b> to confirm</Label>
                  <Input id="us-start-word" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" className="h-8" />
                </div>
              )}
            </div>
          )}
        </div>
        <DialogFooter className="gap-2">
          {pv.confirm_token && (left > 0 ? <span className="mr-auto self-center text-xs text-muted-foreground">confirm within {left}s</span>
            : <Button variant="ghost" size="sm" className="mr-auto" onClick={onRecheck}><LuRefreshCw /> Check again</Button>)}
          <Button variant="outline" onClick={onClose} disabled={start.isPending}>Cancel</Button>
          <Button variant={live ? 'destructive' : 'default'} onClick={go} disabled={!can}>
            {start.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Start {live ? 'real-money' : 'paper'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function StopDialog({ system, onClose }: { system: UsSystem; onClose: () => void }) {
  const { stop } = useUsActions()
  const [closeAll, setCloseAll] = useState(false)
  const go = () => stop.mutate({ id: system.id, closeAll }, {
    onSuccess: () => { toast.success(`${system.label} stopped`); onClose() },
    onError: (e) => toast.error('Couldn’t stop', { description: e.message }),
  })
  return (
    <Dialog open onOpenChange={(o) => !o && !stop.isPending && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>Stop {system.label}?</DialogTitle>
          <DialogDescription>It stops placing new orders. Open positions stay unless you tick the box below.</DialogDescription></DialogHeader>
        <label className="flex items-start gap-2 text-sm"><Checkbox checked={closeAll} onCheckedChange={(v) => setCloseAll(!!v)} className="mt-0.5" /><span>Also sell all its open positions now</span></label>
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={onClose} disabled={stop.isPending}>Cancel</Button>
          <Button variant="destructive" onClick={go} disabled={stop.isPending}>{stop.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuSquare />} Stop</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ────────────────────────────────────────────────────────────── scan result
function ScanResult({ r }: { r: UsScan }) {
  return (
    <div className="space-y-2 rounded-lg border p-3 text-sm">
      <p className="text-xs text-muted-foreground">As of {etStamp(r.as_of)} · nothing was ordered</p>
      <div><b>Would buy ({r.buys.length})</b>
        {r.buys.length ? <ul className="ml-4 list-disc">{r.buys.map((b) => <li key={b.symbol}><b>{b.symbol}</b> about {usd(b.usd)} near {usd(b.ref_price)} <span className="text-muted-foreground">— {b.reason}</span></li>)}</ul>
          : <span className="text-muted-foreground"> nothing</span>}</div>
      <div><b>Would sell ({r.sells.length})</b>
        {r.sells.length ? <ul className="ml-4 list-disc">{r.sells.map((b) => <li key={b.symbol}><b>{b.symbol}</b> <span className="text-muted-foreground">— {b.reason}</span></li>)}</ul>
          : <span className="text-muted-foreground"> nothing</span>}</div>
      <div><b>Watching ({r.watch.length})</b>
        {r.watch.length ? <p className="text-muted-foreground">{r.watch.slice(0, 12).map((w) => `${w.symbol} ${num(w.dist_pct)}% away${w.candidate ? ' (candidate)' : ''}`).join(' · ')}</p>
          : <span className="text-muted-foreground"> nothing</span>}</div>
    </div>
  )
}

// ────────────────────────────────────────────────────────────── one system card
function SystemCard({ s, selected, onSelect }: { s: UsSystem; selected: boolean; onSelect: () => void }) {
  const { scan, preview } = useUsActions()
  const keys = numericKeys(s)
  const [capital, setCapital] = useState(capitalOf(s))
  const [vals, setVals] = useState<Record<string, number>>(() => Object.fromEntries(keys.map((k) => [k, Number(s.config[k] ?? s.defaults[k])])))
  const [live, setLive] = useState(false)
  const [pv, setPv] = useState<UsPreview | null>(null)
  const [stopping, setStopping] = useState(false)
  const body = () => ({ config: { ...s.config, ...vals, capital_usd: capital }, live, capital_usd: capital })
  const review = () => preview.mutate({ id: s.id, body: body() }, { onSuccess: setPv, onError: (e) => toast.error('Couldn’t check the plan', { description: e.message }) })
  const sm = s.summary
  return (
    <div className={cn('space-y-3 rounded-lg border p-4', selected && 'border-primary')} data-testid={`us-card-${s.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <b className="text-base">{s.label}</b>
        <ToneBadge>{KIND_LABEL[s.kind] || s.kind}</ToneBadge>
        {s.running ? (s.mode === 'live' ? <LiveBadge>live</LiveBadge> : <ToneBadge tone="warning">paper</ToneBadge>) : <span className="text-xs text-muted-foreground">stopped</span>}
        <Button size="sm" variant="ghost" className="ml-auto h-7" onClick={onSelect} aria-pressed={selected}>{selected ? 'Shown below' : 'Show details'}</Button>
      </div>
      <p className="text-sm text-muted-foreground">{s.about}</p>
      <div className="grid grid-cols-2 gap-2 text-xs text-muted-foreground sm:grid-cols-4">
        <span>Next run <b className="text-foreground">{s.running ? etStamp(s.next_run) : '—'}</b></span>
        <span>Positions <b className="text-foreground">{sm.positions}</b></span>
        <span>Value <b className="text-foreground">{usd(sm.value_usd)}</b></span>
        <span>P&amp;L <b className={tone(sm.pnl_usd)}>{pnlUsd(sm.pnl_usd)}</b></span>
      </div>
      {!s.running && (
        <div className="space-y-3 rounded-lg bg-muted/30 p-3">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="grid gap-1"><Label htmlFor={`cap-${s.id}`} className="text-xs text-muted-foreground">Capital (USD)</Label>
              <Input id={`cap-${s.id}`} type="number" inputMode="decimal" min={0} className="h-9" value={Number.isFinite(capital) ? capital : ''} onChange={(e) => setCapital(Number(e.target.value))} /></div>
            {keys.map((k) => (
              <div key={k} className="grid gap-1"><Label htmlFor={`${k}-${s.id}`} className="text-xs capitalize text-muted-foreground">{label(k)}</Label>
                <Input id={`${k}-${s.id}`} type="number" inputMode="decimal" step="any" className="h-9" value={Number.isFinite(vals[k]) ? vals[k] : ''} onChange={(e) => setVals((v) => ({ ...v, [k]: Number(e.target.value) }))} /></div>
            ))}
          </div>
          <label className="flex items-center gap-3 text-sm">
            <button type="button" role="switch" aria-checked={live} aria-label="Live (real money)" onClick={() => setLive((v) => !v)}
              className={cn('relative h-6 w-11 shrink-0 rounded-full border transition-colors', live ? 'border-destructive bg-destructive' : 'bg-muted')}>
              <span className={cn('absolute top-0.5 size-5 rounded-full bg-background shadow transition-all', live ? 'left-[22px]' : 'left-0.5')} />
            </button>
            <span>Live (real money) {live ? <b className="text-destructive">— uses up to {usd(capital)} of real money</b> : <span className="text-muted-foreground">— off: paper only</span>}</span>
          </label>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {s.running
          ? <Button size="sm" variant="destructive" onClick={() => setStopping(true)}><LuSquare /> Stop</Button>
          : <Button size="sm" onClick={review} disabled={preview.isPending || !(capital > 0)}>{preview.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Start</Button>}
        <Button size="sm" variant="outline" onClick={() => scan.mutate(s.id, { onError: (e) => toast.error('Scan failed', { description: e.message }) })} disabled={scan.isPending}>
          {scan.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuSearch />} What would it do now?</Button>
      </div>
      {scan.data && scan.variables === s.id && <ScanResult r={scan.data} />}
      {pv && <UsStartDialog system={s} pv={pv} capital={capital} onClose={() => { setPv(null); preview.reset() }} onRecheck={review} />}
      {stopping && <StopDialog system={s} onClose={() => setStopping(false)} />}
    </div>
  )
}

// ────────────────────────────────────────────────────────────── dashboard
function Banner({ us }: { us: UsOverview }) {
  const live = us.app_mode === 'live'
  return (
    <Alert>
      <AlertTitle>Paper money is the default</AlertTitle>
      <AlertDescription>
        <p>Every system starts on a virtual account that follows real US prices, so you can watch it work without risking anything.
          Going live needs two things: <b>Upstox US trading activated</b> on your account and the app switched to <b>live mode</b>. Then flip “Live (real money)” on a system, review the plan and confirm.</p>
        <p className="mt-1 text-xs">App mode: <b>{us.app_mode}</b>{!live && ' — live orders stay blocked until it is live'}.</p>
      </AlertDescription>
    </Alert>
  )
}

function StatusRow({ us }: { us: UsOverview }) {
  const c = us.connection
  const running = us.systems.filter((s) => s.running).length
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Stat label="US market" value={us.market.open ? 'Open' : us.market.holiday ? 'Closed (holiday)' : 'Closed'} note={`checked ${etStamp(us.market.checked_at)}`} />
      <Stat label="Price data" value={c.data.ok ? 'Healthy' : 'Problem'} valueClass={c.data.ok ? 'text-success' : 'text-destructive'}
        note={c.data.ok ? `last ok ${etStamp(c.data.last_ok)} · free public source, can be delayed` : c.data.last_error || 'no data'} />
      <Stat label="Upstox" value={c.upstox ? 'Connected' : 'Not connected'} note={`US trading ${c.us_activated == null ? 'unknown' : c.us_activated ? 'activated' : 'not activated'}`} />
      <Stat label="Systems running" value={running} note={`of ${us.systems.length}`} />
    </div>
  )
}

const orderCols = [
  { key: 'time', label: 'Time (ET)', align: 'left' as const, render: (o: UsOrder) => etStamp(o.time) },
  { key: 'symbol', label: 'Symbol', align: 'left' as const, render: (o: UsOrder) => <b>{o.symbol}</b> },
  { key: 'side', label: 'Side', align: 'left' as const, render: (o: UsOrder) => <ToneBadge tone={o.side === 'BUY' ? 'success' : 'danger'}>{o.side}</ToneBadge> },
  { key: 'qty', label: 'Qty', render: (o: UsOrder) => num(o.qty) },
  { key: 'price', label: 'Price', render: (o: UsOrder) => usd(o.price) },
  { key: 'status', label: 'Status', align: 'left' as const },
  { key: 'mode', label: 'Mode', align: 'left' as const, render: (o: UsOrder) => (o.mode === 'live' ? <ToneBadge tone="danger">real money</ToneBadge> : <ToneBadge tone="warning">paper</ToneBadge>) },
]

function Detail({ id }: { id: string }) {
  const q = useUsSystem(id)
  const d = q.data
  const rows = useMemo<TradeRow[]>(() => (d?.positions || []).map((p) => ({
    id: p.symbol, symbol: p.symbol, side: 'LONG' as const, quantity: p.qty, entry: p.entry, now: p.last, live: true, pnl: p.pnl, stop: p.stop, target: p.target,
    opened: p.opened_at, kind: 'US stock', tags: [d?.system.mode === 'live' ? 'real money' : 'paper'],
  })), [d])
  const feed = useMemo(() => (d?.events || []).map((e, i) => feedFromText({ id: `${e.time}-${i}`, time: e.time, level: e.level, symbol: e.symbol, message: e.message }, d?.system.mode === 'live' ? 'live' : 'paper')), [d])
  if (q.isLoading) return <Loading />
  if (q.error) return <p className="text-sm text-destructive">{(q.error as Error).message}</p>
  if (!d) return null
  return (
    <div className="space-y-4">
      <Section title={`Open positions · ${d.system.label}`} description="Live prices from the free public source (can be delayed).">
        <TradeList rows={rows} empty="No open positions." />
      </Section>
      <Section title="Recent orders" description="Times are US Eastern (ET).">
        <DataTable rows={d.orders} columns={orderCols} empty="No orders yet." />
      </Section>
      <Section title="Activity" description="What the system checked, decided and did.">
        <ActivityFeed items={feed} empty="No activity yet." />
      </Section>
    </div>
  )
}

function PaperAccount({ us }: { us: UsOverview }) {
  const p = us.paper
  return (
    <Section title="Paper account" description="The app’s virtual US account. Read-only here.">
      <div className="grid gap-3 sm:grid-cols-2">
        <Stat label="Cash" value={usd(p.cash)} />
        <Stat label="Equity" value={usd(p.equity)} />
      </div>
      <div className="mt-3">
        <DataTable rows={p.holdings} empty="No paper holdings." columns={[
          { key: 'symbol', label: 'Symbol', align: 'left', render: (h) => <b>{h.symbol}</b> },
          { key: 'qty', label: 'Qty', render: (h) => num(h.qty) },
          { key: 'avg', label: 'Avg', render: (h) => usd(h.avg) },
          { key: 'last', label: 'Last', render: (h) => usd(h.last) },
          { key: 'value', label: 'Value', render: (h) => usd(h.value) },
          { key: 'pnl', label: 'P&L', render: (h) => <span className={tone(h.pnl)}>{pnlUsd(h.pnl)}</span> },
        ]} />
      </div>
    </Section>
  )
}

export function UsDashboard() {
  const q = useUs()
  const [picked, setPicked] = useState<string | null>(null)
  const us = q.data
  if (q.isLoading) return <Loading />
  if (q.error || !us) return <Alert variant="destructive"><AlertTitle>Couldn’t load US stocks</AlertTitle><AlertDescription>{(q.error as Error | null)?.message || 'No data'}</AlertDescription></Alert>
  const sel = picked && us.systems.some((s) => s.id === picked) ? picked : us.systems.find((s) => s.running)?.id || us.systems[0]?.id
  return (
    <div className="space-y-4">
      <Banner us={us} />
      <StatusRow us={us} />
      <Section title="Systems" description="Each system is its own bot; they can run side by side. “What would it do now?” only looks, it never orders.">
        <div className="grid gap-3 lg:grid-cols-2">
          {us.systems.map((s) => <SystemCard key={s.id} s={s} selected={s.id === sel} onSelect={() => setPicked(s.id)} />)}
        </div>
      </Section>
      {sel && <Detail id={sel} />}
      <PaperAccount us={us} />
    </div>
  )
}

// ────────────────────────────────────────────────────────────── backtest
const METRIC_ROWS: [string, (m: NonNullable<ReturnType<typeof useUsActions>['backtest']['data']>['metrics']) => string][] = [
  ['Total return', (m) => pct(m.return_pct)], ['CAGR', (m) => pct(m.cagr_pct)], ['Max drawdown', (m) => pct(m.max_drawdown_pct)],
  ['Trades', (m) => String(m.trades)], ['Win rate', (m) => `${num(m.win_rate_pct)}%`], ['Profit factor', (m) => num(m.profit_factor)],
  ['Average hold (days)', (m) => num(m.avg_hold_days)], ['Fees paid', (m) => usd(m.fees_paid)], ['Time invested', (m) => `${num(m.exposure_pct)}%`],
  ['Final equity', (m) => usd(m.final_equity)],
]

export function UsBacktestPage() {
  const us = useUs().data
  const { backtest } = useUsActions()
  const systems = us?.systems || []
  const [sys, setSys] = useState('')
  const cur = systems.find((s) => s.id === sys) || systems[0]
  const [symText, setSymText] = useState<string | null>(null)
  const [years, setYears] = useState(5)
  const [cash, setCash] = useState(10000)
  const defaultSyms = Array.isArray(cur?.config.symbols) ? (cur.config.symbols as string[]).join(', ') : Array.isArray(cur?.defaults.symbols) ? (cur.defaults.symbols as string[]).join(', ') : ''
  const text = symText ?? defaultSyms
  const run = () => cur && backtest.mutate({
    system: cur.id, config: { ...cur.defaults, ...cur.config }, years: Math.min(10, Math.max(1, years || 5)), start_cash: cash,
    symbols: text.split(/[,\s]+/).map((x) => x.trim().toUpperCase()).filter(Boolean),
  }, { onError: (e) => toast.error('Backtest failed', { description: e.message }) })
  const r = backtest.data
  const curve = useMemo<EquityPoint[]>(() => {
    let peak = 0
    return (r?.equity || []).map((p) => { peak = Math.max(peak, p.v); return { date: p.t.slice(0, 10), equity: p.v, drawdown_pct: peak ? (p.v / peak - 1) * 100 : 0 } })
  }, [r])
  const bh = r?.metrics.buy_hold
  return (
    <div className="space-y-4">
      <Section title="US stocks backtest" description="A system’s rules on past daily prices, after fees. Choose the system, stocks, years and starting cash.">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="grid gap-1"><Label className="text-xs text-muted-foreground">System</Label>
            <Select value={cur?.id || ''} onValueChange={(v) => { setSys(v); setSymText(null) }}>
              <SelectTrigger className="h-9" aria-label="System"><SelectValue placeholder="System" /></SelectTrigger>
              <SelectContent>{systems.map((s) => <SelectItem key={s.id} value={s.id}>{s.label}</SelectItem>)}</SelectContent>
            </Select></div>
          <div className="grid gap-1 sm:col-span-2"><Label htmlFor="us-bt-symbols" className="text-xs text-muted-foreground">Symbols (comma separated)</Label>
            <Input id="us-bt-symbols" className="h-9" value={text} onChange={(e) => setSymText(e.target.value)} placeholder="AAPL, MSFT, SPY" /></div>
          <div className="grid grid-cols-2 gap-3">
            <div className="grid gap-1"><Label htmlFor="us-bt-years" className="text-xs text-muted-foreground">Years (1-10)</Label>
              <Input id="us-bt-years" type="number" min={1} max={10} className="h-9" value={years} onChange={(e) => setYears(Number(e.target.value))} /></div>
            <div className="grid gap-1"><Label htmlFor="us-bt-cash" className="text-xs text-muted-foreground">Starting cash ($)</Label>
              <Input id="us-bt-cash" type="number" min={0} className="h-9" value={cash} onChange={(e) => setCash(Number(e.target.value))} /></div>
          </div>
        </div>
        <div className="mt-3"><Button onClick={run} disabled={!cur || backtest.isPending || !text.trim()}>{backtest.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Run backtest</Button></div>
        {backtest.error && <p className="mt-3 text-sm text-destructive">{backtest.error.message}</p>}
      </Section>
      <Alert><AlertTitle>Past results do not predict the future</AlertTitle>
        <AlertDescription>A backtest shows what the rules would have done on old prices. It can’t include every real-world cost, and markets change. Use it to compare ideas, not to promise profit.</AlertDescription></Alert>
      {r && (
        <>
          <Section title="Result" description={`${r.system} · ${r.symbols.join(', ')} · ${r.from} to ${r.to}`}>
            <div className="grid gap-4 lg:grid-cols-2">
              <table className="w-full text-sm" aria-label="Metrics"><tbody>
                {METRIC_ROWS.map(([k, f]) => <tr key={k} className="border-b last:border-0"><th scope="row" className="py-1.5 text-left font-normal text-muted-foreground">{k}</th><td className="py-1.5 text-right tabular-nums">{f(r.metrics)}</td></tr>)}
              </tbody></table>
              <div className="rounded-lg border bg-muted/30 p-3 text-sm" data-testid="us-buy-hold">
                <b>Buy and hold comparison</b>
                <p className="mt-1 text-muted-foreground">Holding the same stocks without trading would have returned <b className={tone(bh)}>{pct(bh)}</b>; the system returned <b className={tone(r.metrics.return_pct)}>{pct(r.metrics.return_pct)}</b>.</p>
              </div>
            </div>
          </Section>
          {curve.length > 1 && <Section title="Equity curve"><EquityChart curve={curve} currency="USD" /></Section>}
          <Section title={`Trades (${r.trades.length})`}>
            <TradesTable trades={r.trades} />
          </Section>
        </>
      )}
    </div>
  )
}

const TRADE_COLS = ['symbol', 'entry_date', 'exit_date', 'entry', 'exit', 'qty', 'pnl', 'pnl_pct', 'reason']
function TradesTable({ trades }: { trades: Record<string, unknown>[] }) {
  if (!trades.length) return <p className="text-sm text-muted-foreground">No trades.</p>
  const present = TRADE_COLS.filter((k) => trades.some((t) => t[k] != null))
  const keys = present.length ? present : Object.keys(trades[0]).slice(0, 8)
  const fmt = (k: string, v: unknown) => (v == null ? '—' : typeof v === 'number' ? (k === 'pnl' ? pnlUsd(v) : k.endsWith('pct') ? pct(v) : num(v)) : String(v))
  return (
    <DataTable rows={trades.map((t, i) => ({ ...t, _i: i }))} empty="No trades." pageSize={20} columns={keys.map((k) => ({
      key: k, label: label(k), align: typeof trades[0][k] === 'number' ? undefined : ('left' as const),
      render: (t: Record<string, unknown>) => <span className={k === 'pnl' || k === 'pnl_pct' ? tone(Number(t[k])) : ''}>{fmt(k, t[k])}</span>,
    }))} />
  )
}

// ────────────────────────────────────────────────────────────── rules
const SYSTEM_RULES: [string, string][] = [
  ['US 52-week breakout', 'Daily, after the US close. Buys liquid stocks closing within 2% of their 52-week high on above-average volume and above their 200-day average (up to 5 at once, 15% each). Sells when the close falls under a trailing stop (7% below the entry or the 20-day EMA, whichever is higher). Backtest on 5 years of real prices (60 large stocks, fees included): about +51% against +56% for just holding SPY, with roughly half the drawdown (-12% against -25%).'],
  ['US dual momentum', 'Once a month, ranks SPY, QQQ, TLT and GLD by their 3 and 6 month returns and holds the best two only while they are positive and above their 200-day average; empty slots sit in cash (SGOV). Backtest on 10 years of real prices: about +121% against +218% for SPY, with a smaller drawdown (-20% against -34%). It lowers risk and gives up return.'],
  ['US opening range breakout', 'Intraday on 5 big tech stocks. Buys when a candle closes above the high of the first 30 minutes (with volume), exits under the range midpoint, at 2x the risk, or at 15:50 ET. Nothing is held overnight. Only 58 days of 5-minute history exist for free: 18 trades, mostly losers (profit factor 0.2). NOT shown to be profitable; use paper only.'],
  ['US RSI(2) mean reversion', 'Daily on SPY and QQQ. Buys when the 2-day RSI drops under 10 while the price is above its 200-day average, sells when RSI goes over 70, after 10 days, or at a 6% stop. Backtest on 10 years of real prices: it wins 67% of its trades but ends about -2% after the 0.1% brokerage on every order. NOT shown to be profitable at these costs; use paper only.'],
]
const UPSTOX_RULES: [string, string][] = [
  ['No shorting, no leverage', 'Upstox US accounts here are cash accounts: you can only buy what you can pay for and sell what you own. All four systems are long only.'],
  ['$1 minimum brokerage', 'Each order costs at least $1, so keep every order at $500 to $1,000 or more; otherwise fees eat the gain.'],
  ['Fractional shares', 'Not every stock can be bought in fractions. The app checks this before ordering and rounds to whole shares when needed.'],
  ['3 orders per second, market holidays', 'Upstox limits orders to 3 per second, so the app paces them. Orders only go out when the US market is open; holidays and early closes are respected.'],
]
const CAPS: [string, string][] = [
  ['Capital cap', 'A system never uses more than the capital you set on its card.'],
  ['Paper by default', 'Live is off until you switch it on, review the plan and confirm (live also needs typing START).'],
  ['Every start is confirmed', 'Preview, then confirm. Nothing starts without it, and the confirmation expires after a short time.'],
]

export function UsRulesPage() {
  const grid = (rows: [string, string][]) => (
    <dl className="grid gap-3 sm:grid-cols-2">
      {rows.map(([k, v]) => <div key={k} className="rounded-lg border bg-muted/30 p-3"><dt className="text-sm font-medium">{k}</dt><dd className="text-sm text-muted-foreground">{v}</dd></div>)}
    </dl>
  )
  return (
    <div className="space-y-4">
      <Section title="The four systems">{grid(SYSTEM_RULES)}</Section>
      <Section title="Upstox US rules">{grid(UPSTOX_RULES)}</Section>
      <Section title="Safety caps">{grid(CAPS)}</Section>
      <Alert><AlertTitle>Prices come from a free public source</AlertTitle>
        <AlertDescription>Quotes and candles for US stocks come from a free public data source, which can be delayed or briefly unavailable. That is why live trading is opt-in: paper first, and watch the data health on the Dashboard. US market times are shown in Eastern Time (ET).</AlertDescription></Alert>
    </div>
  )
}

// ────────────────────────────────────────────────────────────── Home card
export function UsSummary() {
  const us = useUs().data
  if (!us) return null
  const running = us.systems.filter((s) => s.running)
  return (
    <div className="space-y-1 text-sm">
      <p>{running.length ? <b>{running.length} of {us.systems.length} systems running</b> : <span className="text-muted-foreground">No system running</span>}</p>
      <p className="text-muted-foreground">Paper equity <b className="text-foreground">{usd(us.paper.equity)}</b> · market {us.market.open ? 'open' : 'closed'}</p>
    </div>
  )
}
