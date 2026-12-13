/**
 * Crypto by hand (Mudrex futures): order ticket + open positions with Close — paper or real money (the app's mode).
 * Every order and close goes through a preview with checks and a confirm popup. Prices are live (no cache).
 */
import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { LuArrowDownRight, LuArrowUpRight, LuCircleCheck, LuLoaderCircle, LuRotateCcw, LuTriangleAlert, LuX } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'
import { api } from '../api/client'
import type { CryptoManualPreview, CryptoManualStatus } from '@/types/api'
import { NoMatch, distinctFacet, useCardFilter, type Facet } from './CardFilter'
import CryptoPosCard from './CryptoPosCard'
import PositionList from './CryptoPositionList'
import Section from './Section'
import { ToneBadge } from './badges'
import { inr, pnlInr, tone } from '../format'

const KEY = ['crypto', 'manual']
const COINS = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'XRPUSDT', 'BNBUSDT', 'DOGEUSDT']

export function useCryptoManual() {
  // live numbers: re-read every 10 s, never kept offline
  return useQuery({ queryKey: KEY, queryFn: api.crypto.manual.positions, refetchInterval: 10_000, retry: false })
}

function ModeBadge({ mode }: { mode: string }) {
  return mode === 'paper' ? <ToneBadge tone="warning">PAPER — virtual ₹</ToneBadge> : <ToneBadge tone="danger">REAL money — Mudrex</ToneBadge>
}

export default function CryptoTradePanel({ ticket = true }: { ticket?: boolean }) {
  const q = useCryptoManual()
  const st = q.data
  const err = q.error && <p className="flex gap-1.5 text-sm text-destructive"><LuTriangleAlert className="mt-0.5 shrink-0" />{q.error.message}</p>
  return (
    <>
      {ticket && (
        <Section title="Trade by hand" collapsible defaultOpen={false} actions={st && <ModeBadge mode={st.mode} />}
          description="Your own crypto futures orders. Each one is checked and needs your confirmation.">
          {err}
          <Ticket balance={st?.balance} mode={st?.mode} />
        </Section>
      )}
      <Section title="Open positions" description="Everything open on your account (placed by hand or by the bot), with live price and P&L."
        actions={st && !ticket && <ModeBadge mode={st.mode} />}>
        {!ticket && err}
        {st && <Positions st={st} ticket={ticket} />}
      </Section>
      {st && (
        <Section title="Closed positions" description={st.mode === 'paper' ? 'Your closed paper trades, newest first.' : 'Closed and liquidated positions on Mudrex, newest first.'}>
          <PositionList rows={st.closed} closed />
        </Section>
      )}
    </>
  )
}

function Ticket({ balance, mode }: { balance?: number; mode?: string }) {
  const [form, setForm] = useState({ symbol: 'BTCUSDT', margin: 3000, leverage: 2, stop_loss_pct: 2 })
  const [coins, setCoins] = useState(true)   // coin-style (buy only, 1x) or futures (long / short, leverage)
  const [pv, setPv] = useState<CryptoManualPreview | null>(null)
  const preview = useMutation({ mutationFn: api.crypto.manual.preview, onSuccess: setPv })
  const go = (side: 'LONG' | 'SHORT') => preview.mutate({ ...form, ...(coins ? { leverage: 1 } : {}), side })
  return (
    <div className="space-y-3">
      <div className="inline-flex rounded-lg border p-0.5 text-sm">
        {([[true, 'Coins (spot-style)'], [false, 'Futures']] as const).map(([v, label]) => (
          <button key={label} type="button" onClick={() => setCoins(v)}
            className={cn('rounded-md px-3 py-1', coins === v ? 'bg-primary text-primary-foreground' : 'text-muted-foreground')}>{label}</button>
        ))}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {COINS.map((c) => (
          <button key={c} type="button" onClick={() => setForm({ ...form, symbol: c })}
            className={cn('rounded-full border px-3 py-1 text-xs font-medium', form.symbol === c ? 'border-primary bg-primary/10 text-primary' : 'hover:bg-muted')}>
            {c.replace('USDT', '')}
          </button>
        ))}
      </div>
      <div className={cn('grid gap-2', coins ? 'grid-cols-2' : 'grid-cols-3')}>
        <div className="grid gap-1"><Label htmlFor="cm-margin">{coins ? 'Amount ₹' : 'Margin ₹'}</Label>
          <Input id="cm-margin" type="number" inputMode="numeric" min={0} step={500} value={form.margin} onChange={(e) => setForm({ ...form, margin: Number(e.target.value) })} /></div>
        {!coins && <div className="grid gap-1"><Label htmlFor="cm-lev">Leverage</Label>
          <Input id="cm-lev" type="number" inputMode="numeric" min={1} max={10} value={form.leverage} onChange={(e) => setForm({ ...form, leverage: Number(e.target.value) })} /></div>}
        <div className="grid gap-1"><Label htmlFor="cm-sl">Stop-loss %</Label>
          <Input id="cm-sl" type="number" inputMode="decimal" min={0.2} step={0.5} value={form.stop_loss_pct} onChange={(e) => setForm({ ...form, stop_loss_pct: Number(e.target.value) })} /></div>
      </div>
      <p className="text-xs text-muted-foreground">
        {balance != null ? <>Available {inr(balance)} in the {mode === 'paper' ? 'paper' : 'Futures'} wallet · </> : null}
        {coins ? 'coin-style: buy only, 1x (no borrowed money); sell with Close below' : 'isolated margin'}; the stop-loss {mode === 'paper' ? 'is watched against the live price' : 'sits on Mudrex'}.
      </p>
      <div className={cn('grid gap-2', coins ? 'grid-cols-1' : 'grid-cols-2')}>
        <Button className="bg-success text-white hover:bg-success/90" onClick={() => go('LONG')} disabled={preview.isPending}>
          {preview.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuArrowUpRight />} {coins ? `Buy ${form.symbol.replace('USDT', '')}` : 'Buy / Long'}
        </Button>
        {!coins && <Button variant="destructive" onClick={() => go('SHORT')} disabled={preview.isPending}>
          <LuArrowDownRight /> Sell / Short
        </Button>}
      </div>
      {preview.error && <p className="text-sm text-destructive">{preview.error.message}</p>}
      <ConfirmOrder pv={pv} onClose={() => setPv(null)} />
    </div>
  )
}

function Checks({ pv }: { pv: CryptoManualPreview }) {
  return (
    <ul className="space-y-1 text-sm">
      {pv.checks.map((c) => (
        <li key={c.check} className="flex gap-2">
          {c.ok ? <LuCircleCheck className="mt-0.5 shrink-0 text-success" /> : <LuTriangleAlert className={cn('mt-0.5 shrink-0', c.blocking ? 'text-destructive' : 'text-warning')} />}
          <span className="min-w-0"><b>{c.check}</b> — {c.detail}</span>
        </li>
      ))}
    </ul>
  )
}

function ConfirmOrder({ pv, onClose }: { pv: CryptoManualPreview | null; onClose: () => void }) {
  const qc = useQueryClient()
  const close = pv?.kind === 'crypto_manual_close'
  const place = useMutation({
    mutationFn: (token: string) => (close ? api.crypto.manual.close(token) : api.crypto.manual.place(token)),
    onSuccess: () => {
      toast.success(close ? `Closed ${pv?.symbol}` : `${pv?.plan.side} ${pv?.symbol} placed`)
      qc.invalidateQueries({ queryKey: ['crypto'] })
      onClose()
    },
  })
  const p = pv?.plan
  const live = pv?.mode !== 'paper'
  return (
    <Dialog open={!!pv} onOpenChange={(o) => !o && !place.isPending && (place.reset(), onClose())}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">{close ? `Close ${pv?.symbol}?` : `${pv?.action} ${pv?.symbol}?`} {pv && <ModeBadge mode={pv.mode} />}</DialogTitle>
          <DialogDescription>Nothing is sent until you press the button below.</DialogDescription>
        </DialogHeader>
        {pv && p && <>
          {close ? (
            <p className="text-sm">{p.side} {p.quantity} · entry {p.entry_price?.toLocaleString()} · now {p.ltp?.toLocaleString() ?? '—'} ·
              P&L <b className={tone(p.pnl ?? 0)}>{pnlInr(p.pnl)}</b></p>
          ) : (
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-sm">
              <dt className="text-muted-foreground">Quantity</dt><dd>{p.quantity} {pv.symbol.replace('USDT', '')} at market (~{p.price?.toLocaleString()} USDT)</dd>
              <dt className="text-muted-foreground">Margin</dt><dd>{inr(p.margin ?? 0)} · {p.leverage}x isolated</dd>
              <dt className="text-muted-foreground">Stop-loss</dt><dd>{p.stop_loss ?? '—'} ({p.stop_loss_pct}%) · max loss ≈ {inr(p.max_loss_inr ?? 0)}</dd>
            </dl>
          )}
          <Checks pv={pv} />
          {place.error && <p className="text-sm text-destructive">{place.error.message}</p>}
        </>}
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={onClose} disabled={place.isPending}>Cancel</Button>
          <Button variant={live ? 'destructive' : 'default'} disabled={!pv?.confirm_token || place.isPending}
            onClick={() => pv?.confirm_token && place.mutate(pv.confirm_token)}>
            {place.isPending && <LuLoaderCircle className="animate-spin" />}
            {pv?.blocked_by.length ? `Blocked: ${pv.blocked_by.join(', ')}` : close ? (live ? 'Close on Mudrex' : 'Close paper position')
              : live ? 'Place real order' : 'Place paper order'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Positions({ st, ticket }: { st: CryptoManualStatus; ticket: boolean }) {
  const qc = useQueryClient()
  const [pv, setPv] = useState<CryptoManualPreview | null>(null)
  const closePv = useMutation({ mutationFn: api.crypto.manual.closePreview, onSuccess: setPv })
  const facets = useMemo<Facet<CryptoManualStatus['positions'][number]>[]>(() => [
    { key: 'side', label: 'Side', get: (p) => p.side, options: [{ value: 'LONG', label: 'LONG' }, { value: 'SHORT', label: 'SHORT' }] },
    { key: 'pnl', label: 'P&L', get: (p) => (p.pnl == null ? null : p.pnl > 0 ? 'profit' : p.pnl < 0 ? 'loss' : 'flat'), options: [{ value: 'profit', label: 'In profit' }, { value: 'loss', label: 'In loss' }] },
    distinctFacet('coin', 'Coin', st.positions, (p) => p.symbol, 12, (v) => v.replace(/USDT$/, '')),
  ], [st.positions])
  const { shown, bar } = useCardFilter(st.positions, facets, (p) => `${p.symbol} ${p.side}`, 'Search coin or side')
  const reset = useMutation({ mutationFn: api.crypto.manual.resetPaper, onSuccess: () => { qc.invalidateQueries({ queryKey: KEY }); toast.success('Paper crypto account reset') } })
  return (
    <div className="mt-4 space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h4 className="text-sm font-medium">{ticket ? (st.mode === 'paper' ? 'Open positions (paper)' : 'Open positions on Mudrex') : (st.mode === 'paper' ? 'Paper account' : 'Mudrex futures wallet')}</h4>
        {st.mode === 'paper' && <Button size="sm" variant="ghost" onClick={() => reset.mutate()} disabled={reset.isPending}><LuRotateCcw /> Reset paper</Button>}
      </div>
      {bar}
      {st.positions.length > 0 && !shown.length && <NoMatch />}
      {shown.length > 0 && (() => {
        const total = shown.reduce((a, p) => a + (p.pnl ?? 0), 0)
        return (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-muted/50 px-3 py-2 text-sm">
            <span className="text-muted-foreground">Open P&L · {shown.length} positions</span>
            <b className={cn('tabular-nums', tone(total))}>{pnlInr(total)}</b>
          </div>
        )
      })()}
      {st.positions.length ? shown.map((p) => (
        <CryptoPosCard key={String(p.id)} side={p.side} symbol={p.symbol} quantity={p.quantity} entry={p.entry_price} now={p.ltp}
          pnl={p.pnl} stop={p.stop_loss} leverage={p.leverage}
          action={<Button size="sm" variant="outline" onClick={() => closePv.mutate(p.symbol)} disabled={closePv.isPending}>
            <LuX /> {p.side === 'LONG' && String(p.leverage ?? '') === '1' ? 'Sell' : 'Close'}</Button>} />
)) : <p className="text-sm text-muted-foreground">None open.</p>}
      {closePv.error && <p className="text-sm text-destructive">{closePv.error.message}</p>}
      <ConfirmOrder pv={pv} onClose={() => setPv(null)} />
    </div>
  )
}
