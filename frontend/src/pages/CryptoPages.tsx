/**
 * Crypto futures on Mudrex — 9/21 EMA crossover + 200 EMA trend filter, 24/7.
 *   Today      bot status, latest signal per coin, positions, start (confirmed) / stop, activity log
 *   Backtest   the rules on Mudrex's past candles, after fees and slippage
 *   Rules      how it trades + Connect Mudrex (API secret, stored encrypted)
 */
import { useEffect, useMemo, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { api } from '../api/client'
import {
  LuBan, LuBitcoin, LuCircleCheck, LuKeyRound, LuListPlus, LuLoaderCircle, LuPlay, LuRefreshCw, LuSquare,
  LuTriangleAlert, } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { setSelectedBot, useCrypto, useCryptoActions } from '@/api/queries'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'
import type { CoinCheck, CryptoBacktest, CryptoTrade, CryptoEvent, CryptoForm, CryptoPreview, CryptoStatus } from '@/types/api'
import { systemHref } from '../app/nav'
import { ToneBadge } from '../components/badges'
import DataTable, { type Column } from '../components/DataTable'
import ConfirmDialog, { type ConfirmRequest } from '../components/ConfirmDialog'
import { MudrexCard, SpotHint } from '../components/MudrexConnect'
import LiveBadge from '../components/LiveBadge'
import { NoMatch, useCardFilter, type Facet } from '../components/CardFilter'
import { ActivityFeed, type FeedItem, type FeedKind } from '../components/ActivityFeed'
import PositionList from '../components/CryptoPositionList'
import CryptoTradePanel from '../components/CryptoTradePanel'
import Info from '../components/Info'
import Section from '../components/Section'
import Stat from '../components/Stat'
import { dateTime, inr, pnlInr, istStamp, num, pct, tone } from '../format'

const COINS = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'XRPUSDT', 'BNBUSDT', 'DOGEUSDT']
const local = istStamp
const pickForm = (c: CryptoStatus['config']): CryptoForm => ({
  symbols: c.symbols, timeframe: c.timeframe, leverage: c.leverage, risk_per_trade_pct: c.risk_per_trade_pct,
  dry_run: c.dry_run, max_margin_inr: c.max_margin_inr, style: c.style || 'futures', max_open_positions: c.max_open_positions ?? 5,
  strategy: c.strategy || 'donchian', channel_entry: c.channel_entry ?? 40, channel_exit: c.channel_exit ?? 20, adx_min: c.adx_min ?? 20,
  st_period: c.st_period ?? 10, st_mult: c.st_mult ?? 4, mom_lookback: c.mom_lookback ?? 90, mom_enter_pct: c.mom_enter_pct ?? 3,
  trail_mult: c.trail_mult ?? 1,
})

function Loading() {
  return <div className="flex justify-center p-10 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>
}

function useStatus() {
  const q = useCrypto()
  return { st: q.data, error: q.error as Error | null, loading: q.isLoading }
}

// ─────────────────────────────────────────────────────────────── shared form
function Field({ label, info, children }: { label: string; info?: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1.5">
      <Label className="flex items-center gap-1 text-xs text-muted-foreground">{label}{info && <Info term={info} />}</Label>
      {children}
    </div>
  )
}

const MAX_COINS = 100

function CoinPicker({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const [text, setText] = useState('')
  const [res, setRes] = useState<CoinCheck | null>(null)
  const check = useMutation({
    mutationFn: api.crypto.checkCoins,
    onSuccess: (r) => {
      setRes(r)
      const merged = Array.from(new Set([...value, ...r.valid]))
      onChange(merged.slice(0, MAX_COINS))
      if (merged.length > MAX_COINS) toast.warning(`Only the first ${MAX_COINS} coins are kept`)
      setText('')
    },
  })
  const all = Array.from(new Set([...COINS, ...value]))
  const toggle = (s: string) => onChange(value.includes(s) ? value.filter((x) => x !== s) : [...value, s].slice(0, MAX_COINS))
  return (
    <div className="space-y-2">
      <div className="flex max-h-48 flex-wrap gap-1.5 overflow-y-auto">
        {all.map((s) => (
          <button key={s} type="button" onClick={() => toggle(s)}
            className={cn('rounded-full border px-3 py-1 text-xs font-medium transition-colors',
              value.includes(s) ? 'border-primary bg-primary text-primary-foreground' : 'text-muted-foreground hover:bg-muted')}>
            {s.replace(/USDT$/, '')}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span>{value.length} of {MAX_COINS} coins picked — tap a coin to remove it</span>
        {value.length > 0 && <Button type="button" size="sm" variant="ghost" className="h-7" onClick={() => onChange([])}>Clear all</Button>}
      </div>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} aria-label="Coins, comma separated"
        className="w-full min-w-0 rounded-md border border-input bg-transparent px-3 py-2 text-base shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 md:text-sm"
        placeholder="Paste many coins, comma separated — e.g. BTC, ETH, SOL, XRP, ADA, DOGE, AVAX, LINK" />
      <Button type="button" size="sm" variant="outline" onClick={() => check.mutate(text)} disabled={!text.trim() || check.isPending}>
        {check.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuListPlus />} Check with Mudrex & add
      </Button>
      {check.error && <p className="text-xs text-destructive">{check.error.message}</p>}
      {res && (
        <div className="space-y-1 rounded-lg border p-2 text-xs">
          <p><b className="text-success">{res.valid.length} added</b> (traded on Mudrex futures).</p>
          {res.renamed.length > 0 && <p className="text-muted-foreground">Listed under another name: {res.renamed.map((r) => `${r.coin} → ${r.as.replace(/USDT$/, '')}`).join(', ')}</p>}
          {res.skipped.length > 0 && <p className="text-muted-foreground">Skipped: {res.skipped.map((r) => `${r.coin} (${r.reason})`).join(', ')}</p>}
        </div>
      )}
    </div>
  )
}

/** Coins (spot-style: buy / sell, long only, 1x) or Futures (long + short, leverage). */
export function StylePicker({ value, onChange }: { value: 'futures' | 'spot'; onChange: (v: 'futures' | 'spot') => void }) {
  const opts = [
    { v: 'spot' as const, title: 'Coins (spot-style)', text: 'Buy on a bullish signal, sell back to cash on a bearish one. Never short, 1x — no borrowed money.' },
    { v: 'futures' as const, title: 'Futures', text: 'Long and short, with leverage up to the cap.' },
  ]
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {opts.map((o) => (
        <button key={o.v} type="button" onClick={() => onChange(o.v)}
          className={cn('rounded-lg border p-3 text-left text-sm transition-colors', value === o.v ? 'border-primary bg-primary/5' : 'hover:bg-muted')}>
          <div className="font-medium">{o.title}</div>
          <div className="text-xs text-muted-foreground">{o.text}</div>
        </button>
      ))}
      {value === 'spot' && <p className="text-xs text-muted-foreground sm:col-span-2">Mudrex’s API can’t buy coins directly, so this runs on your Mudrex futures wallet
        with long-only, 1x limits — it behaves like holding the coin, plus small funding fees.</p>}
    </div>
  )
}

const STRATEGY_ORDER = ['donchian', 'supertrend', 'momentum', 'ema'] as const
const STRATEGY_HINT: Record<string, string> = {
  donchian: 'Tested on BTC and ETH, 4h, since mid-2021: profitable with the lowest drawdown.',
  supertrend: 'Tested: profitable on BTC and ETH, fewer trades, calmer.',
  momentum: 'Tested: the best return of the four, with larger drawdowns.',
  ema: 'Tested: barely profitable after fees. Kept for comparison.',
}

/** The few numbers of the chosen strategy (the defaults are the tested ones). */
function StrategyNumbers({ form, set }: { form: CryptoForm; set: (p: Partial<CryptoForm>) => void }) {
  const cur = form.strategy || 'donchian'
  const n = (key: keyof CryptoForm, label: string, step = 1, min = 0, max?: number) => (
    <Field label={label} key={key}>
      <Input type="number" inputMode="decimal" step={step} min={min} max={max} className="h-9" value={Number.isFinite(form[key] as number) ? (form[key] as number) : ''}
        onChange={(e) => set({ [key]: Number(e.target.value) } as Partial<CryptoForm>)} />
    </Field>
  )
  if (cur === 'ema') return null
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {cur === 'donchian' && <>{n('channel_entry', 'Breakout candles', 1, 5, 200)}{n('channel_exit', 'Exit candles', 1, 2, 100)}{n('adx_min', 'Min trend strength (ADX)', 1, 0, 50)}</>}
      {cur === 'supertrend' && <>{n('st_period', 'ATR length', 1, 5, 50)}{n('st_mult', 'Band multiplier', 0.5, 1, 6)}</>}
      {cur === 'momentum' && <>{n('mom_lookback', 'Look-back (candles)', 10, 10, 500)}{n('mom_enter_pct', 'Enter beyond ± %', 0.5, 0, 30)}</>}
    </div>
  )
}

/** Which entry / exit rule to use (Backtest page) + its numbers. */
function StrategyPicker({ form, set, st }: { form: CryptoForm; set: (p: Partial<CryptoForm>) => void; st: CryptoStatus }) {
  const meta = st.defaults.strategies
  const cur = form.strategy || 'donchian'
  return (
    <div className="grid gap-2">
      <div className="text-sm font-medium">Strategy</div>
      <div className="grid gap-2 sm:grid-cols-2">
        {STRATEGY_ORDER.map((k) => (
          <button key={k} type="button" onClick={() => set({ strategy: k })}
            className={cn('rounded-lg border p-3 text-left text-sm transition-colors', cur === k ? 'border-primary bg-primary/5' : 'hover:bg-muted')}>
            <div className="font-medium">{meta?.[k]?.label || k}</div>
            <div className="text-xs text-muted-foreground">{meta?.[k]?.about}</div>
            <div className="mt-1 text-xs text-muted-foreground">{STRATEGY_HINT[k]}</div>
          </button>
        ))}
      </div>
      <StrategyNumbers form={form} set={set} />
    </div>
  )
}

/** The four bots, one per strategy. They all run side by side; pick one to see and control it. */
function StrategiesCard({ st }: { st: CryptoStatus }) {
  const meta = st.defaults.strategies
  const bots = Object.fromEntries((st.bots || []).map((b) => [b.id, b]))
  const running = (st.bots || []).filter((b) => b.running).length
  return (
    <Section title="Strategies" defaultOpen
      description={`${running ? `${running} bot${running === 1 ? '' : 's'} running. ` : ''}Each strategy is its own bot and they can all run at the same time. Pick one to start, watch or stop it.`}>
      <div className="grid gap-2 sm:grid-cols-2">
        {STRATEGY_ORDER.map((k) => {
          const b = bots[k]
          const on = st.selected === k
          return (
            <button key={k} type="button" onClick={() => setSelectedBot(k)}
              className={cn('rounded-lg border p-3 text-left text-sm transition-colors', on ? 'border-primary bg-primary/5' : 'hover:bg-muted')}>
              <div className="flex flex-wrap items-center gap-2 font-medium">{meta?.[k]?.label || k}
                {b?.running ? (b.mode === 'live' ? <LiveBadge>live</LiveBadge> : <ToneBadge tone="warning">dry run</ToneBadge>) : <span className="text-xs font-normal text-muted-foreground">stopped</span>}
                {on && <span className="text-xs font-normal text-primary">· shown below</span>}</div>
              <div className="text-xs text-muted-foreground">{meta?.[k]?.about}</div>
              <div className="mt-1 text-xs text-muted-foreground">{b?.running ? `${b.symbols.map((x) => x.replace(/USDT$/, '')).join(', ')} · ${b.timeframe}` : STRATEGY_HINT[k]}</div>
            </button>
          )
        })}
      </div>
      <p className="mt-3 text-sm"><a className="text-primary underline-offset-4 hover:underline" href={systemHref('crypto', 'backtest')}>Backtest and compare them →</a></p>
    </Section>
  )
}

function SettingsFields({ form, set, st, showDryRun = true, showStrategy = true }: {
  form: CryptoForm; set: (p: Partial<CryptoForm>) => void; st: CryptoStatus; showDryRun?: boolean; showStrategy?: boolean
}) {
  const caps = st.defaults.caps || { max_leverage: 3, max_margin_inr: 5000 }
  const paperApp = st.app_mode === 'paper'
  const numIn = (v: number, on: (n: number) => void, step = 1, min = 0, max?: number) => (
    <Input type="number" inputMode="decimal" step={step} min={min} max={max} value={Number.isFinite(v) ? v : ''}
      onChange={(e) => on(Number(e.target.value))} className="h-9" />
  )
  return (
    <div className="grid gap-4">
      {showStrategy ? <StrategyPicker form={form} set={set} st={st} /> : <StrategyNumbers form={form} set={set} />}
      <StylePicker value={form.style || 'futures'} onChange={(style) => set({ style, ...(style === 'spot' ? { leverage: 1 } : {}) })} />
      <Field label="Coins (Mudrex USDT perpetuals)"><CoinPicker value={form.symbols} onChange={(symbols) => set({ symbols })} /></Field>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Field label="Candle">
          <Select value={form.timeframe} onValueChange={(timeframe) => set({ timeframe })}>
            <SelectTrigger className="h-9 w-full"><SelectValue /></SelectTrigger>
            <SelectContent>{(st.defaults.timeframes || ['1h', '4h']).map((t) => <SelectItem key={t} value={t}>{t}</SelectItem>)}</SelectContent>
          </Select>
        </Field>
        <Field label={form.style === 'spot' ? 'Leverage (coin-style: 1x)' : `Leverage (max ${caps.max_leverage}x)`} info="crypto_isolated">
          {form.style === 'spot' ? <Input value="1x" disabled className="h-9" /> : numIn(form.leverage, (leverage) => set({ leverage }), 1, 1, caps.max_leverage)}
        </Field>
        <Field label="Risk % per trade" info="crypto_risk">{numIn(form.risk_per_trade_pct, (risk_per_trade_pct) => set({ risk_per_trade_pct }), 0.25, 0.1, 5)}</Field>
        <Field label="Trailing stop (× stop distance, 0 = off)">
          {numIn(form.trail_mult ?? 1, (trail_mult) => set({ trail_mult }), 0.25, 0, 5)}
        </Field>
        <Field label="Max open positions">
          {numIn(form.max_open_positions ?? 5, (max_open_positions) => set({ max_open_positions }), 1, 1, 50)}
        </Field>
        <Field label={`Max margin / trade (₹, ≤ ${num(caps.max_margin_inr)})`}>
          {numIn(form.max_margin_inr, (max_margin_inr) => set({ max_margin_inr }), 500, 100, caps.max_margin_inr)}
        </Field>
      </div>
      {showDryRun && (
        <label className={cn('flex items-start gap-2 rounded-lg border p-3 text-sm', form.dry_run ? 'border-warning/40 bg-warning/5' : 'border-destructive/40 bg-destructive/5')}>
          <Checkbox checked={form.dry_run || paperApp} disabled={paperApp} onCheckedChange={(v) => set({ dry_run: !!v })} className="mt-0.5" />
          <span><b>Dry run</b> <Info term="crypto_dry_run" /> — simulate only, send nothing to Mudrex.
            {paperApp ? <span className="block text-xs text-muted-foreground">The app is in PAPER mode, so the bot always runs as a dry run.</span>
              : !form.dry_run && <span className="block text-xs text-destructive">Unticked: the bot places REAL futures orders with your money.</span>}
          </span>
        </label>
      )}
    </div>
  )
}

// ─────────────────────────────────────────────────────────────── Today
export function StartDialog({ pv, onClose, onRecheck }: { pv: CryptoPreview; onClose: () => void; onRecheck: () => void }) {
  const { start } = useCryptoActions()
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
  const can = pv.confirm_token && ack && left > 0 && !start.isPending && (!live || typed.trim().toUpperCase() === 'START')
  const go = () => pv.confirm_token && start.mutate(pv.confirm_token, {
    onSuccess: () => { toast.success(`Crypto bot started${live ? '' : ' (dry run)'}`, { description: 'It acts 2 s after the next candle closes.' }); onClose() },
    onError: (e) => toast.error('Couldn’t start the bot', { description: e.message }),
  })
  return (
    <Dialog open onOpenChange={(o) => !o && !start.isPending && onClose()}>
      <DialogContent className="max-h-[92svh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2"><LuBitcoin /> Start the crypto bot
            {live ? <ToneBadge tone="danger">REAL money</ToneBadge> : <ToneBadge tone="warning">dry run</ToneBadge>}</DialogTitle>
          <DialogDescription>
            {live ? 'Once started it places real Mudrex futures orders by itself, day and night, without asking again.'
              : 'Dry run: every order is logged and simulated. Nothing is sent to Mudrex.'}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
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
          {!!pv.blocked_by.length && (
            <Alert variant="destructive"><AlertTitle>Can’t start</AlertTitle><AlertDescription>Fix: {pv.blocked_by.join(', ')}</AlertDescription></Alert>
          )}
          {pv.confirm_token && (
            <div className={cn('space-y-3 rounded-lg border p-3 text-sm', live ? 'border-destructive/40 bg-destructive/5' : 'border-warning/40 bg-warning/5')}>
              <label className="flex items-start gap-2">
                <Checkbox checked={ack} onCheckedChange={(v) => setAck(!!v)} className="mt-0.5" />
                <span>I understand the bot will <b>open and close leveraged futures positions by itself, 24/7</b> with {live ? <b>my real money</b> : 'virtual money'} —
                  up to {inr(pv.plan.max_margin_inr)} margin per trade at {pv.plan.leverage}x — and that I can stop it at any time.</span>
              </label>
              {live && (
                <div className="grid gap-1">
                  <Label htmlFor="crypto-start-word" className="text-xs text-muted-foreground">Type <b className="text-foreground">START</b> to confirm</Label>
                  <Input id="crypto-start-word" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" className="h-8" />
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
            {start.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Start {live ? 'real' : 'dry-run'} bot
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function StartPanel({ st }: { st: CryptoStatus }) {
  const { preview } = useCryptoActions()
  const [form, setForm] = useState<CryptoForm>(() => pickForm(st.config))
  const [open, setOpen] = useState(false)
  const set = (p: Partial<CryptoForm>) => setForm((f) => ({ ...f, ...p }))
  const review = () => preview.mutate({ ...form, strategy: st.selected }, {
    onSuccess: () => setOpen(true),
    onError: (e) => toast.error('Check failed', { description: e.message }),
  })
  return (
    <Section title={`Start the ${st.defaults.strategies?.[st.selected]?.label || st.selected} bot`} description="Nothing starts until you confirm on the next screen. It acts from the next candle close. Other strategies keep running on their own.">
      <SettingsFields form={{ ...form, strategy: st.selected }} set={set} st={st} showStrategy={false} />
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Button onClick={review} disabled={preview.isPending || !form.symbols.length}>
          {preview.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Check and start
        </Button>
        {!st.connection.connected && (
          <span className="text-xs text-muted-foreground">Mudrex not connected — a dry run still works. <a className="text-primary underline-offset-4 hover:underline" href={systemHref('crypto', 'rules')}>Connect Mudrex</a></span>
        )}
      </div>
      {open && preview.data && <StartDialog pv={preview.data} onClose={() => { setOpen(false); preview.reset() }} onRecheck={review} />}
    </Section>
  )
}

type SigEntry = [string, CryptoStatus['signals'][string]]
const sigKind = (s: SigEntry[1]) => (s.entry ? (s.entry === 'LONG' ? 'long' : 'short') : s.cross_up ? 'up' : s.cross_down ? 'down' : 'none')
const SIG_FACETS: Facet<SigEntry>[] = [
  { key: 'signal', label: 'Signal', get: ([, s]) => sigKind(s), options: [
    { value: 'long', label: 'LONG signal' }, { value: 'short', label: 'SHORT signal' }, { value: 'up', label: 'Crossed up' }, { value: 'down', label: 'Crossed down' }, { value: 'none', label: 'No crossover' }] },
  { key: 'trend', label: 'Trend', get: ([, s]) => s.trend, options: [{ value: 'up', label: 'Trend up' }, { value: 'down', label: 'Trend down' }] },
]

function SignalCards({ st }: { st: CryptoStatus }) {
  // signals and crossovers first, then the rest A–Z; a fixed-height box that scrolls (many coins)
  const rank = (s: CryptoStatus['signals'][string]) => (s.entry ? 0 : s.cross_up || s.cross_down ? 1 : 2)
  const all = useMemo(() => Object.entries(st.signals).sort(([a, x], [b, y]) => rank(x) - rank(y) || a.localeCompare(b)), [st.signals])
  const { shown: entries, bar } = useCardFilter(all, SIG_FACETS, ([sym, s]) => `${sym} ${sigKind(s)} ${s.entry || ''} ${s.trend || ''}`, 'Search coin, e.g. BTC')
  if (!all.length) return null
  const sig = all.filter(([, s]) => s.entry).length
  const crossed = all.filter(([, s]) => !s.entry && (s.cross_up || s.cross_down)).length
  return (
    <div className="space-y-2">
    <p className="text-xs text-muted-foreground">{all.length} coins · {sig} signal{sig === 1 ? '' : 's'} · {crossed} other crossover{crossed === 1 ? '' : 's'} — listed first; scroll for the rest</p>
    {bar}
    {!entries.length && <NoMatch />}
    <div className="max-h-96 overflow-y-auto overscroll-contain rounded-lg pr-1 [scrollbar-gutter:stable]">
    <div className="grid gap-3 sm:grid-cols-2">
      {entries.map(([sym, s]) => (
        <div key={sym} className="rounded-lg border p-3 text-sm">
          <div className="mb-1 flex items-center justify-between gap-2">
            <b>{sym}</b>
            {s.entry ? <ToneBadge tone={s.entry === 'LONG' ? 'success' : 'danger'}>{s.entry} signal</ToneBadge>
              : <ToneBadge tone="muted">{s.cross_up ? 'crossed up' : s.cross_down ? 'crossed down' : 'no crossover'}</ToneBadge>}
          </div>
          <div className="grid grid-cols-2 gap-x-3 text-xs text-muted-foreground tabular-nums">
            <span>Close {num(s.close)}</span><span>Trend <b className={s.trend === 'up' ? 'text-success' : 'text-destructive'}>{s.trend || '—'}</b></span>
            <span>EMA 9 / 21 {num(s.ema_fast)} / {num(s.ema_slow)}</span><span>EMA 200 {num(s.ema_trend)}</span>
            <span>ATR {num(s.atr)}</span><span>Candle {dateTime(s.candle_time)} IST</span>
          </div>
        </div>
      ))}
    </div>
    </div>
    </div>
  )
}

/** Reads a crypto log line into a feed item (the server sends plain text). */
function cryptoFeed(e: CryptoEvent, i: number): FeedItem {
  const m = e.message
  const side = /\b(LONG|SHORT)\b/.exec(m)?.[1] as 'LONG' | 'SHORT' | undefined
  const dry = /DRY RUN/.test(m)
  let kind: FeedKind = 'check'
  if (e.level === 'error') kind = 'error'
  else if (/skipped|no duplicate|not opening|no new entry/i.test(m)) kind = 'skipped'
  else if (/Bot started/.test(m)) kind = 'started'
  else if (/Bot stopped/.test(m)) kind = 'stopped'
  else if (/stop-loss hit|Closed /.test(m)) kind = 'closed'
  else if (/ opened$/.test(m)) kind = 'opened'
  else if (/Placing|would place/.test(m)) kind = 'order'
  else if (e.level === 'warn') kind = 'warn'
  else if (e.level === 'signal' || /crossover/.test(m) && !/no crossover/.test(m)) kind = 'signal'
  const close = /closed ([\d,.]+) ·/.exec(m)?.[1]
  const trend = /trend (up|down)/.exec(m)?.[1]
  const cross = /(bullish|bearish) 9\/21/.exec(m)?.[1]
  const pos = /position (LONG|SHORT|none)/.exec(m)?.[1]
  const candle = /Candle (\d\d:\d\d) IST/.exec(m)?.[1]
  const pnl = /P&L ₹(-?[\d,.]+)/.exec(m)?.[1]
  const chips: NonNullable<FeedItem['chips']> = []
  if (trend) chips.push({ label: `trend ${trend}`, tone: trend === 'up' ? 'success' : 'danger' })
  if (cross) chips.push({ label: `${cross} crossover`, tone: cross === 'bullish' ? 'success' : 'danger' })
  if (pos) chips.push({ label: `position ${pos}`, tone: 'muted' })
  if (pnl) chips.push({ label: `P&L ${pnl.startsWith('-') ? '-' : '+'}₹${pnl.replace('-', '')}`, tone: pnl.startsWith('-') ? 'danger' : 'success' })
  return { id: `${e.time}-${i}`, time: e.time, kind, symbol: e.symbol, side, chips,
    text: candle ? `Candle ${candle} IST closed at ${close}` : m,
    mode: dry ? 'dry' : ['opened', 'closed', 'order'].includes(kind) ? 'real' : undefined }
}

function ActivityLog({ events }: { events: CryptoEvent[] }) {
  const items = useMemo(() => events.map(cryptoFeed), [events])
  return <ActivityFeed items={items} symbolLabel={(v) => v.replace(/USDT$/, '')} empty="Nothing yet — the bot logs every candle it checks." placeholder="Search the log, e.g. BTC or skipped" />
}

/** The bot's coins on one line (ellipsis) + a link that opens the full list. */
function CoinLine({ symbols }: { symbols: string[] }) {
  const [open, setOpen] = useState(false)
  const short = (s: string) => s.replace(/USDT$/, '')
  return (
    <span className="flex min-w-0 items-center gap-2">
      <span className="min-w-0 flex-1 truncate">{symbols.map(short).join(', ')}</span>
      {symbols.length > 1 && (
        <button type="button" onClick={() => setOpen(true)} className="shrink-0 font-medium text-primary underline underline-offset-2">
          All {symbols.length} coins
        </button>
      )}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{symbols.length} coins the bot watches</DialogTitle>
            <DialogDescription>Mudrex USDT perpetuals, in the order you added them.</DialogDescription>
          </DialogHeader>
          <div className="flex max-h-[60svh] flex-wrap gap-1.5 overflow-y-auto overscroll-contain">
            {symbols.map((s) => <span key={s} className="rounded-full border px-2.5 py-0.5 text-xs font-medium">{short(s)}</span>)}
          </div>
          <DialogFooter><Button variant="outline" onClick={() => setOpen(false)}>Close</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </span>
  )
}

function RunningPanel({ st }: { st: CryptoStatus }) {
  const { stop } = useCryptoActions()
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null)
  const live = st.bot.mode === 'live'
  const ask = (closeAll: boolean) => setConfirm({
    title: closeAll ? 'Stop the bot and close its positions?' : 'Stop the bot?',
    description: closeAll ? `Every open position in the bot's ${st.config.symbols.length} coin${st.config.symbols.length === 1 ? '' : 's'} is closed now${live ? ' at market with real orders' : ''}.`
      : 'No new trades. Open positions stay open with their exchange stop-loss.',
    confirm: closeAll ? 'Stop & close all' : 'Stop',
    onConfirm: () => stop.mutate(closeAll, {
      onSuccess: () => { toast.success('Crypto bot stopped'); setConfirm(null) },
      onError: (e) => toast.error('Stop failed', { description: e.message }),
    }),
  })
  const c = st.config
  // P&L of this run: dry run = virtual balance change since the start + open positions; live = open positions
  // (Mudrex gives no per-run realised total, so it is the open P&L only)
  const openPnl = (live ? st.account?.positions || [] : Object.values(st.paper?.positions || {}))
    .reduce((a, p) => a + (Number(p.unrealized_pnl) || 0), 0)
  const sinceStart = live ? (st.account?.positions ? openPnl : null) : st.paper ? st.paper.balance - st.paper.start_balance + openPnl : null
  const stopButtons = <>
    <Button size="sm" variant="outline" onClick={() => ask(false)}><LuSquare /> Stop</Button>
    <Button size="sm" variant="destructive" onClick={() => ask(true)}>Stop & close all</Button>
  </>
  return (
    <Section title={<span className="flex flex-wrap items-center gap-2">Bot running {live ? <LiveBadge /> : <ToneBadge tone="warning">dry run</ToneBadge>}{st.config.style === 'spot' && <ToneBadge tone="success">coins · long only 1x</ToneBadge>}</span>}
      description={<span className="block min-w-0 space-y-0.5">
        <CoinLine symbols={c.symbols} />
        <span className="block"><b>{st.defaults.strategies?.[c.strategy || 'ema']?.label || c.strategy}</b> · {c.timeframe} · {c.leverage}x isolated · risk {c.risk_per_trade_pct}% · max {inr(c.max_margin_inr)} margin
          {c.max_open_positions ? ` · max ${c.max_open_positions} open` : ''}</span>
      </span>}
      actions={<div className="hidden gap-2 sm:flex">{stopButtons}</div>}>
      <div className="mb-3 flex gap-2 sm:hidden">{stopButtons}</div>
      <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-3">
        <span className="text-muted-foreground">Started <b className="text-foreground">{local(st.bot.started_at)}</b></span>
        <span className="text-muted-foreground">Last check <b className="text-foreground">{local(st.bot.last_tick)}</b></span>
        <span className="text-muted-foreground">Next check <b className="text-foreground">{local(st.bot.next_tick)}</b></span>
        <span className="text-muted-foreground">{live ? 'Open P&L' : 'P&L since start'}{' '}
          <b className={sinceStart == null ? 'text-foreground' : tone(sinceStart)}>{pnlInr(sinceStart)}</b></span>
      </div>
      {!st.runner.alive && (
        <Alert className="mt-3"><LuTriangleAlert /><AlertTitle>Runner not seen in the last 2 minutes</AlertTitle>
          <AlertDescription>The server may be restarting. It picks the bot up again by itself.</AlertDescription></Alert>
      )}
      <ConfirmDialog open={confirm} onClose={() => setConfirm(null)} busy={stop.isPending} />
    </Section>
  )
}

export function CryptoTodayPage() {
  const { st, error, loading } = useStatus()
  if (loading) return <Loading />
  if (error || !st) return <Alert variant="destructive"><AlertTitle>Couldn’t load the crypto bot</AlertTitle><AlertDescription>{error?.message}</AlertDescription></Alert>
  const paper = st.paper
  const running = !!st.bot.running
  const dry = running ? st.bot.mode !== 'live' : st.config.dry_run
  const acct = st.account
  const openRows = dry ? Object.values(paper?.positions || {}) : acct?.positions || []
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Bot" value={running ? (st.bot.mode === 'live' ? <LiveBadge className="px-3 py-1 text-base">Live</LiveBadge> : 'Dry run') : 'Stopped'}
          valueClass={running ? 'text-warning' : 'text-muted-foreground'} note={running ? `next check ${local(st.bot.next_tick)}` : 'not trading'} />
        <Stat label="Mudrex" value={st.connection.connected ? 'Connected' : 'Not connected'} icon={LuKeyRound}
          note={st.connection.hint ? `secret ${st.connection.hint}` : 'connect in Rules & settings'} href={systemHref('crypto', 'rules')} />
        <Stat label="Futures balance" value={acct?.balance != null ? inr(acct.balance) : '—'}
          note={acct?.error ? 'couldn’t read it' : acct?.spot?.withdrawable != null ? `Spot wallet ${inr(acct.spot.withdrawable)}` : 'INR futures wallet'} />
        <Stat label="Dry-run balance" value={paper ? inr(paper.balance) : '—'}
          note={paper ? <span className={tone(paper.balance - paper.start_balance)}>{pnlInr(paper.balance - paper.start_balance)} since start</span> : 'virtual money'} />
      </div>
      {acct?.ok !== false && acct?.balance != null && <SpotHint conn={{ connected: true, source: null, hint: null, saved_at: null, bot: { running: false, mode: null }, ok: true, balance: acct.balance, spot: acct.spot }} />}
      {acct?.error && <Alert><LuTriangleAlert /><AlertTitle>Mudrex account</AlertTitle><AlertDescription className="break-words">{acct.error}</AlertDescription></Alert>}
      <StrategiesCard st={st} />
      {running ? <RunningPanel st={st} /> : <StartPanel key={st.selected} st={st} />}
      <CryptoTradePanel ticket={false} />
      <Section title="Latest closed candle" defaultOpen={false} description="What the rules say right now, per coin (updated each check).">
        {Object.keys(st.signals).length ? <SignalCards st={st} /> : <p className="text-sm text-muted-foreground">Shown after the bot’s first check.</p>}
      </Section>
      {dry && (
        <Section title="Bot dry-run positions" term="crypto_dry_run">
          <PositionList rows={openRows} />
          <h4 className="mb-2 mt-4 text-sm font-medium">Closed</h4>
          <PositionList rows={paper?.closed || []} closed />
        </Section>
      )}
      <Section title="Activity" defaultOpen={false} description="Every candle, signal, order payload and error (also in the server’s trading_bot.log).">
        <ActivityLog events={st.events} />
      </Section>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────── Positions
// ─────────────────────────────────────────────────────────────── Backtest
function Sparkline({ points }: { points: { time: string; value: number }[] }) {
  if (points.length < 2) return null
  const vals = points.map((p) => p.value)
  const lo = Math.min(...vals, 100), hi = Math.max(...vals, 100)
  const x = (i: number) => (i / (points.length - 1)) * 300
  const y = (v: number) => 80 - ((v - lo) / (hi - lo || 1)) * 76 - 2
  const up = vals[vals.length - 1] >= 100
  return (
    <svg viewBox="0 0 300 80" className="h-20 w-full" preserveAspectRatio="none" aria-label="Equity curve">
      <line x1="0" x2="300" y1={y(100)} y2={y(100)} className="stroke-muted-foreground/40" strokeDasharray="3 3" />
      <polyline fill="none" strokeWidth="1.5" className={up ? 'stroke-success' : 'stroke-destructive'}
        points={points.map((p, i) => `${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')} />
    </svg>
  )
}

const TRADE_COLS: Column<CryptoTrade>[] = [
  { key: 'entry_time', label: 'Entry', align: 'left', render: (t) => dateTime(t.entry_time) },
  { key: 'side', label: 'Side', align: 'left', render: (t) => <ToneBadge tone={t.side === 'LONG' ? 'success' : 'danger'}>{t.side}</ToneBadge> },
  { key: 'entry', label: 'Entry ₮', render: (t) => num(t.entry) },
  { key: 'exit', label: 'Exit ₮', render: (t) => num(t.exit) },
  { key: 'reason', label: 'Why', align: 'left' },
  { key: 'pnl_pct', label: 'P&L %', render: (t) => <span className={tone(t.pnl_pct)}>{pct(t.pnl_pct)}</span> },
]

function BacktestResult({ res }: { res: CryptoBacktest }) {
  return (
    <div className="space-y-4">
      {res.notes?.map((n) => <p key={n} className="text-sm text-muted-foreground">{n}</p>)}
      {Object.entries(res.symbols).map(([sym, r]) => {
        const m = r.metrics
        return (
          <Section key={sym} title={sym} description={`${dateTime(r.from).slice(0, 10)} → ${dateTime(r.to).slice(0, 10)} · ${r.bars} candles · ${m.longs} long / ${m.shorts} short · ${m.stop_losses} stop-losses${m.trailing_stops ? ` · ${m.trailing_stops} trailing stops` : ''}`}>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              <Stat label="Net return" value={pct(m.net_return_pct)} valueClass={tone(m.net_return_pct)} />
              <Stat label="Win rate" value={`${num(m.win_rate_pct)}%`} />
              <Stat label="Profit factor" term="profit_factor" value={m.profit_factor == null ? '—' : num(m.profit_factor)} valueClass={m.profit_factor != null ? tone(m.profit_factor - 1) : ''} />
              <Stat label="Max drawdown" value={pct(m.max_drawdown_pct)} valueClass="text-destructive" />
              <Stat label="Trades" value={m.total_trades} note={`fees ${num(m.fees_pct_of_capital)}% of capital`} />
            </div>
            <div className="mt-3 rounded-lg border p-2"><Sparkline points={r.curve} /><p className="text-center text-[11px] text-muted-foreground">equity, start = 100</p></div>
            <details className="mt-3">
              <summary className="cursor-pointer text-sm text-primary">Last {r.trades.length} trades</summary>
              <div className="mt-2"><DataTable rows={r.trades} columns={TRADE_COLS} pageSize={25} initialSort={{ key: 'entry_time', dir: 'desc' }} /></div>
            </details>
          </Section>
        )
      })}
    </div>
  )
}

export function CryptoBacktestPage() {
  const { st, error, loading } = useStatus()
  const { backtest } = useCryptoActions()
  const [form, setForm] = useState<CryptoForm | null>(null)
  const [days, setDays] = useState(365)
  useEffect(() => { if (st && !form) setForm(pickForm(st.config)) }, [st, form])
  if (loading || (!form && st)) return <Loading />
  if (error || !st || !form) return <Alert variant="destructive"><AlertTitle>Couldn’t load</AlertTitle><AlertDescription>{error?.message}</AlertDescription></Alert>
  const run = () => backtest.mutate({ ...form, days }, { onError: (e) => toast.error('Backtest failed', { description: e.message }) })
  return (
    <div className="space-y-4">
      <Section title="Backtest" description="Mudrex’s public candles. Signals on closed candles, filled at the next open, 0.12% round-trip fees + slippage. Funding fees are not included.">
        <SettingsFields form={form} set={(p) => setForm({ ...form, ...p })} st={st} showDryRun={false} />
        <div className="mt-4 flex flex-wrap items-end gap-3">
          <Field label="Days of history">
            <Select value={String(days)} onValueChange={(v) => setDays(Number(v))}>
              <SelectTrigger className="h-9 w-32"><SelectValue /></SelectTrigger>
              <SelectContent>{[90, 180, 365, 730, 1095].map((d) => <SelectItem key={d} value={String(d)}>{d} days</SelectItem>)}</SelectContent>
            </Select>
          </Field>
          <Button onClick={run} disabled={backtest.isPending || !form.symbols.length}>
            {backtest.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Run backtest
          </Button>
        </div>
      </Section>
      {backtest.data && <BacktestResult res={backtest.data} />}
    </div>
  )
}

// ─────────────────────────────────────────────────────────────── Rules + Connect Mudrex
export function ConnectMudrex() {
  return (
    <Section title="Connect Mudrex" term="crypto_secret"
      description="Paste the API secret from Mudrex (Profile → API keys). The app never asks for your Mudrex password, PIN or OTP.">
      <MudrexCard />
    </Section>
  )
}

export function CryptoRulesPage() {
  const { st, error, loading } = useStatus()
  if (loading) return <Loading />
  if (error || !st) return <Alert variant="destructive"><AlertTitle>Couldn’t load</AlertTitle><AlertDescription>{error?.message}</AlertDescription></Alert>
  const c = { ...st.defaults, ...st.config }
  const strat = c.strategy || 'donchian'
  const entry: Record<string, [React.ReactNode, React.ReactNode, React.ReactNode]> = {
    donchian: [<>The close is above the highest high of the previous {c.channel_entry} candles, the close is above EMA {c.ema_trend} <Info term="crypto_ema200" />, and ADX is at least {c.adx_min} (a real trend, not chop).</>,
      <>The close is below the lowest low of the previous {c.channel_entry} candles, below EMA {c.ema_trend}, and ADX is at least {c.adx_min}.</>,
      `A close beyond the previous ${c.channel_exit}-candle opposite extreme (a long leaves below the ${c.channel_exit}-candle low) — it lets a winner run, then gives back little.`],
    supertrend: [<>The Supertrend line (ATR {c.st_period}, ×{c.st_mult}) flips to bullish while the close is above EMA {c.ema_trend}.</>,
      <>The Supertrend line flips to bearish while the close is below EMA {c.ema_trend}.</>, 'The Supertrend line flips back.'],
    momentum: [<>The last {c.mom_lookback} candles are up by more than {c.mom_enter_pct}% and the close is above EMA {c.ema_trend}.</>,
      <>The last {c.mom_lookback} candles are down by more than {c.mom_enter_pct}% and the close is below EMA {c.ema_trend}.</>, 'The look-back return fades back through zero.'],
    ema: [<>EMA {c.ema_fast} crosses above EMA {c.ema_slow} and the close is above EMA {c.ema_trend}.</>, <>EMA {c.ema_fast} crosses below EMA {c.ema_slow} and the close is below EMA {c.ema_trend}.</>,
      'The opposite 9/21 crossover.'],
  }
  const [long, short, exit] = entry[strat] || entry.ema
  const rules: [string, React.ReactNode][] = [
    ['When', `24/7, 2 seconds after every ${c.timeframe} candle closes. Only closed candles count — a candle still forming never does.`],
    ['Long', long], ['Short', short],
    ['Stop-loss', <>Sent with the order, held by Mudrex: {c.atr_stop_mult} × ATR({c.atr_period}) from the entry <Info term="crypto_stop" />.</>],
    ['Exit', <>{exit} A stop-loss, break-even move or the daily kill-switch can also close it first.</>],
    ['Size', <>Risk {c.risk_per_trade_pct}% of the balance per trade <Info term="crypto_risk" />, at most {inr(c.max_margin_inr)} margin, {c.leverage}x ISOLATED <Info term="crypto_isolated" /> (cap {c.caps?.max_leverage}x).</>],
    ['Guard rails', `Stops trading for the day at a ${c.max_daily_loss_pct ?? 3}% loss, pauses a coin after ${c.cooldown_losses ?? 3} losses in a row, skips thin-volume candles, and puts a missing stop-loss back.`],
    ['Safety', 'Reads the open position first, so it never doubles up; sets isolated margin + leverage before each entry; retries rate limits / network drops with backoff and never resends an order blindly.'],
    ['Money', `Margin and P&L in ${c.trade_currency}; prices in USDT. Sizing uses about ₹${c.usdt_inr} per USDT.`],
  ]
  return (
    <div className="space-y-4">
      <ConnectMudrex />
      <Section title="How the crypto bot trades" description={`${c.strategies?.[strat]?.label || strat} on Mudrex USDT perpetual futures. Change the strategy where you start the bot.`}>
        <dl className="grid gap-3 sm:grid-cols-2">
          {rules.map(([k, v]) => (
            <div key={k} className="rounded-lg border bg-muted/30 p-3">
              <dt className="text-sm font-medium">{k}</dt>
              <dd className="text-sm text-muted-foreground">{v}</dd>
            </div>
          ))}
        </dl>
        <Alert className="mt-4"><LuTriangleAlert /><AlertTitle>Leverage cuts both ways</AlertTitle>
          <AlertDescription>Futures can lose more than a stock trade. Backtest first and run it as a dry run before using real money.
            Backtests (BTC and ETH, 4h, since mid-2021, 0.5% risk, 2x, fees and slippage included) were profitable for Donchian, Supertrend and momentum, and barely for the 9/21 EMA. Past results do not promise future profit.</AlertDescription></Alert>
        <p className="mt-3 text-sm"><a className="text-primary underline-offset-4 hover:underline" href={systemHref('crypto', 'backtest')}>Backtest these rules →</a></p>
      </Section>
    </div>
  )
}

/** Home card summary. */
export function CryptoSummary() {
  const { data: st } = useCrypto()
  if (!st) return null
  const on = (st.bots || []).filter((b) => b.running)
  return (
    <div className="space-y-1 text-sm">
      {on.length ? on.map((b) => (
        <p key={b.id}>{b.mode === 'live' ? <LiveBadge>Live</LiveBadge> : <b className="text-warning">Dry run</b>} {b.label} · {b.symbols.map((x) => x.replace(/USDT$/, '')).join(', ')}</p>
      )) : <p className="text-muted-foreground">No bot running</p>}
      <p className="text-muted-foreground">Mudrex {st.connection.connected ? `connected (${st.connection.hint})` : 'not connected'}</p>
    </div>
  )
}
