import { useState } from 'react'
import { toast } from '@/lib/toast'
import {
  LuArrowLeftRight, LuCheck, LuChevronDown, LuCircleHelp, LuCopy, LuExternalLink, LuInfo, LuMinus, LuPlus, LuShieldCheck,
} from 'react-icons/lu'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'
import { useQuote } from '../api/queries'
import { useLivePrice } from '@/lib/live'
import { inr } from '../format'

/*
 * "Buy preview": the order exactly as you would fill it in Upstox → Place Order → GTT,
 * laid out like the Upstox panel, with a copy button on every value. Nothing is sent to
 * Upstox from here — it is for placing the order by hand.
 */

// NSE price steps (tick size) by price band — Upstox rejects prices that are not a multiple
import type { ReactNode } from 'react'
import type { BreakoutSettings, Signal } from '@/types/api'

export const tickFor = (p: number): number => (p < 250 ? 0.01 : p < 1000 ? 0.05 : p < 5000 ? 0.1 : p < 10000 ? 0.5 : p < 20000 ? 1 : 5)
export const roundTick = (p: number): number => {
  const t = tickFor(p)
  return Math.round(Math.round(p / t) * t * 100) / 100
}
const f2 = (v: number | null | undefined): string => (v == null || Number.isNaN(v) ? '' : Number(v).toFixed(2))
const UPSTOX = {
  purple: 'bg-[#4f2a8a] text-white', purpleText: 'text-[#4f2a8a]', purpleBorder: 'border-[#4f2a8a]',
  green: 'bg-[#1f7a5a] text-white',
}

async function copy(value: string | number, label: string) {
  try {
    await navigator.clipboard.writeText(String(value))
    toast.success(`Copied ${label}`, { description: String(value), duration: 1500 })
  } catch {
    toast.error('Copy failed — select the value and copy it by hand')
  }
}

/** One value box like Upstox's input, with a copy button. */
function Box({ value, label, prefix, suffix, className = "" }: { value: string | number; label: string; prefix?: ReactNode; suffix?: ReactNode; className?: string }) {
  return (
    <button type="button" onClick={() => copy(value, label)} title={`Copy ${label}`}
      className={`group flex h-10 min-w-0 flex-1 items-center gap-2 rounded border border-[#4f2a8a]/70 bg-white px-3 text-left text-[15px] text-zinc-900 hover:bg-violet-50 ${className}`}>
      {prefix && <span className="text-zinc-500">{prefix}</span>}
      <span className="flex-1 truncate font-medium tabular-nums">{value}</span>
      {suffix && <span className="text-zinc-500">{suffix}</span>}
      <LuCopy className="size-3.5 shrink-0 text-zinc-400 group-hover:text-[#4f2a8a]" />
    </button>
  )
}

function PriceRow({ price, pct, label }: { price: number; pct: number; label: ReactNode }) {
  return (
    <div className="flex items-center gap-2">
      <Box value={f2(price)} label={`${label} price`} prefix="₹" />
      <LuArrowLeftRight className="size-4 shrink-0 text-zinc-400" />
      <Box value={f2(pct)} label={`${label} %`} suffix="%" className="max-w-36" />
    </div>
  )
}

function Tick({ on, children, hint }: { on: boolean; children: ReactNode; hint?: ReactNode }) {
  return (
    <div className="flex items-center gap-2 text-[15px] font-medium text-zinc-900">
      <span className={`flex size-4 items-center justify-center rounded-sm border ${on ? `${UPSTOX.purple} border-transparent` : 'border-zinc-500 bg-white'}`}>
        {on && <LuCheck className="size-3" strokeWidth={3} />}
      </span>
      {children}
      {hint && <span className="ml-auto text-xs font-normal text-zinc-500">{hint}</span>}
    </div>
  )
}

/** Plan numbers for the Upstox GTT form, from a buy-candidate row and the live price. */
/** What to type into Upstox's own Place Order → GTT screen for a buy candidate. */
export interface UpstoxPlan {
  qty: number; ltp: number; entry: number; condition: 'below' | 'above'; entryPct: number
  stop: number; stopPct: number; target: number; targetPct: number; required: number; maxLoss: number; gain: number
}

export function upstoxPlan(row: Pick<Signal, 'price' | 'qty' | 'stop_loss' | 'target'>, ltp: number | null, settings: Pick<BreakoutSettings, 'stop_loss_pct' | 'target_pct'>): UpstoxPlan {
  const entry = roundTick(row.price)
  const stop = roundTick(row.stop_loss ?? entry * (1 - settings.stop_loss_pct / 100))
  const target = roundTick(row.target ?? entry * (1 + settings.target_pct / 100))
  const live = ltp ?? row.price
  return {
    qty: row.qty,
    ltp: live,
    entry,
    condition: live >= entry ? 'below' : 'above',   // Upstox: buy when the price comes to the entry
    entryPct: live ? (Math.abs(entry - live) / live) * 100 : 0,
    stop,
    stopPct: ((entry - stop) / entry) * 100,
    target,
    targetPct: ((target - entry) / entry) * 100,
    required: row.qty * entry,
    maxLoss: row.qty * (stop - entry),
    gain: row.qty * (target - entry),
  }
}

export default function UpstoxOrderPreview({ row, settings, onClose }: { row: Signal; settings: BreakoutSettings; onClose: () => void }) {
  const quote = useQuote(row.symbol)
  const liveQ = useLivePrice({ symbol: row.symbol })                   // Upstox WebSocket tick, when streaming
  const ltp = liveQ?.ltp ?? quote.data?.[row.symbol] ?? null
  const p = upstoxPlan(row, ltp, settings)
  const [tab, setTab] = useState<string>('gtt')
  const validTill = new Date(Date.now() + 365 * 864e5).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' })

  const summary = [
    `${row.symbol} (NSE) — Upstox → Place Order → GTT`,
    `Delivery (Longterm) · Buy · Quantity ${p.qty}`,
    `Place order: If price is ${p.condition} ₹${f2(p.entry)} (${f2(p.entryPct)}%)`,
    `Add stop loss: ₹${f2(p.stop)} (${f2(p.stopPct)}%)`,
    `Add target: ₹${f2(p.target)} (${f2(p.targetPct)}%)`,
    `Trailing stop-loss: off · Required ≈ ${inr(p.required)}`,
  ].join('\n')

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[92svh] overflow-y-auto sm:max-w-3xl" onOpenAutoFocus={(e) => e.preventDefault()}>
        <DialogHeader>
          <DialogTitle>Buy preview — {row.symbol}</DialogTitle>
          <DialogDescription>
            Exactly what to enter in Upstox. Click any value to copy it. Nothing is sent to Upstox from here.
          </DialogDescription>
        </DialogHeader>

        <div className="grid gap-5 md:grid-cols-[380px_1fr]">
          {/* ── replica of the Upstox "Place Order" panel ─────────────────────────── */}
          <div className="overflow-hidden rounded-lg border bg-white text-zinc-900 shadow-sm">
            <div className="flex items-start justify-between px-4 pt-3">
              <div>
                <div className="text-[13px] font-semibold">Place Order</div>
                <div className="mt-2 text-base font-semibold">{row.symbol}</div>
                <div className="text-xs text-zinc-500">{row.name}</div>
              </div>
              <div className="mt-7 text-right text-sm">
                <div className="flex items-center justify-end gap-1.5">
                  <span className="font-medium tabular-nums text-[#1f7a5a]">{ltp != null ? f2(ltp) : f2(row.price)}</span>
                  <span className="font-semibold">NSE</span>
                  <span className={`size-3.5 rounded-full border-4 ${UPSTOX.purpleBorder}`} />
                </div>
                <div className="text-[11px] text-zinc-500">{liveQ ? 'live · streaming' : quote.isFetching ? 'updating…' : ltp != null ? 'live LTP' : 'price at scan'}</div>
              </div>
            </div>

            <div className="mt-3 flex border-b px-4 text-[15px]">
              {[['regular', 'Regular'], ['gtt', 'GTT'], ['mtf', 'MTF']].map(([id, label]) => (
                <button key={id} type="button" onClick={() => setTab(id)}
                  className={`-mb-px border-b-2 px-3 py-2 font-medium ${tab === id ? 'border-zinc-900' : 'border-transparent text-zinc-500'} ${id === 'gtt' && tab === id ? 'bg-violet-50' : ''}`}>
                  {label}{id === 'gtt' && <span className="ml-1.5 rounded bg-[#1f7a5a] px-1 text-[10px] text-white">use this</span>}
                </button>
              ))}
            </div>

            {tab === 'gtt' && (
              <div className="space-y-4 p-4">
                <div className="flex gap-2 rounded border border-zinc-300 p-2.5 text-[13px]">
                  <LuInfo className="mt-0.5 size-4 shrink-0" /> This order is active till {validTill} (1 year).
                </div>
                <div className="grid grid-cols-2 gap-2 text-sm">
                  <div className={`rounded px-3 py-2 text-center font-medium ${UPSTOX.purple}`}>Delivery (Longterm)</div>
                  <div className="rounded border border-zinc-300 bg-zinc-100 px-3 py-2 text-center text-zinc-500">Intraday (Same day)</div>
                </div>
                <div className="grid grid-cols-[1fr_auto] gap-3">
                  <div>
                    <div className="mb-1 flex items-center gap-1 text-[13px] font-semibold">Quantity <LuChevronDown className="size-3.5" /></div>
                    <div className="flex items-center gap-1">
                      <LuMinus className="size-4 text-zinc-400" />
                      <Box value={p.qty} label="quantity" className="text-center" />
                      <LuPlus className="size-4 text-zinc-600" />
                    </div>
                  </div>
                  <div>
                    <div className="mb-1 text-[13px] font-semibold">Side</div>
                    <div className="flex gap-1.5">
                      <div className={`rounded px-5 py-2 text-sm font-medium ${UPSTOX.green}`}>Buy</div>
                      <div className="rounded border border-zinc-300 bg-zinc-100 px-5 py-2 text-sm text-zinc-500">Sell</div>
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-2 rounded border border-teal-300 bg-teal-50/60 p-2 text-xs text-zinc-600">
                  <span className="size-4 rounded-sm border border-zinc-500 bg-white" /> Buy with MTF — <b>leave unticked</b>
                </div>

                <div className="space-y-2">
                  <div className="flex items-center gap-1 text-[13px] font-semibold">
                    Place order <span className={UPSTOX.purpleText}>If price is {p.condition}</span>
                    <LuChevronDown className={`size-3.5 ${UPSTOX.purpleText}`} />
                    <LuCircleHelp className="ml-auto size-4 text-zinc-500" />
                  </div>
                  <PriceRow price={p.entry} pct={p.entryPct} label="entry" />
                </div>

                <div className="space-y-2">
                  <Tick on>Add stop loss <LuShieldCheck className="size-4" /></Tick>
                  <PriceRow price={p.stop} pct={p.stopPct} label="stop loss" />
                </div>
                <Tick on={false} hint="leave unticked">Trailing stop-loss</Tick>
                <div className="space-y-2">
                  <Tick on>Add target</Tick>
                  <PriceRow price={p.target} pct={p.targetPct} label="target" />
                </div>
                <p className="border-t pt-3 text-xs text-zinc-600">I accept the <u>T&amp;C</u> and agree that the execution of the triggered order is not guaranteed.</p>
              </div>
            )}

            {tab === 'regular' && (
              <div className="space-y-3 p-4 text-sm">
                <p className="rounded border border-amber-300 bg-amber-50 p-2.5 text-amber-900">
                  Prefer <b>GTT</b>: it puts the buy, stop loss and target in one order. A Regular buy has <b>no stop loss</b> until
                  you add a GTT for it separately.
                </p>
                <div className="grid grid-cols-2 gap-2">
                  <div><div className="mb-1 text-[13px] font-semibold">Quantity</div><Box value={p.qty} label="quantity" /></div>
                  <div><div className="mb-1 text-[13px] font-semibold">Limit price</div><Box value={f2(p.entry)} label="limit price" prefix="₹" /></div>
                </div>
                <p className="text-xs text-zinc-600">Product: Delivery · Order type: Limit · Then: GTT → Sell, stop loss ₹{f2(p.stop)}, target ₹{f2(p.target)}.</p>
              </div>
            )}

            {tab === 'mtf' && (
              <div className="p-4 text-sm">
                <p className="rounded border border-zinc-300 bg-zinc-50 p-2.5">
                  <b>Don’t use MTF</b> for this system — it buys with your own money (Delivery, ₹{settings.capital_per_stock?.toLocaleString('en-IN')} per stock).
                  MTF borrows from Upstox and charges interest.
                </p>
              </div>
            )}

            <div className="flex items-center justify-between bg-zinc-100 px-4 py-2 text-[13px]">
              <span><u className={UPSTOX.purpleText}>Required:</u> <b className="tabular-nums">{inr(p.required)}</b></span>
              <span className="text-zinc-500">Delivery · own funds</span>
            </div>
            <div className={`py-3 text-center text-base font-semibold ${UPSTOX.green}`}>Review buy order <span className="text-xs font-normal opacity-80">(in Upstox)</span></div>
          </div>

          {/* ── steps + the plan in numbers ─────────────────────────────────────────── */}
          <div className="space-y-4 text-sm">
            <ol className="list-decimal space-y-1.5 pl-5 text-muted-foreground">
              <li>In Upstox, open <b className="text-foreground">{row.symbol}</b> (NSE) → <b className="text-foreground">Buy</b>.</li>
              <li>Choose the <b className="text-foreground">GTT</b> tab and <b className="text-foreground">Delivery (Longterm)</b>.</li>
              <li>Quantity <b className="text-foreground">{p.qty}</b>, Side <b className="text-foreground">Buy</b>, MTF unticked.</li>
              <li>Place order → <b className="text-foreground">If price is {p.condition}</b> → ₹<b className="text-foreground">{f2(p.entry)}</b>.</li>
              <li>Tick <b className="text-foreground">Add stop loss</b> → ₹<b className="text-foreground">{f2(p.stop)}</b>.</li>
              <li>Leave <b className="text-foreground">Trailing stop-loss</b> unticked (raise the stop yourself each week — see below).</li>
              <li>Tick <b className="text-foreground">Add target</b> → ₹<b className="text-foreground">{f2(p.target)}</b>.</li>
              <li>Check <b className="text-foreground">Required ≈ {inr(p.required)}</b> → <b className="text-foreground">Review buy order</b> → place it.</li>
            </ol>

            <div className="grid grid-cols-2 gap-2">
              {[
                ['Investment', inr(p.required), ''],
                ['Live price', ltp != null ? `₹${f2(ltp)}` : '—', ''],
                ['Max loss at stop', inr(p.maxLoss), 'text-destructive'],
                ['If target hits', inr(p.gain), 'text-success'],
              ].map(([k, v, c]) => (
                <div key={k} className="rounded-lg border bg-muted/30 px-3 py-2">
                  <div className="text-xs text-muted-foreground">{k}</div>
                  <div className={`font-semibold tabular-nums ${c}`}>{v}</div>
                </div>
              ))}
            </div>

            <div className="rounded-lg border p-3 text-xs text-muted-foreground">
              <div className="mb-1 font-medium text-foreground">How these numbers were made</div>
              Entry = scan price ₹{f2(row.price)} (rounded to the ₹{tickFor(p.entry)} step).
              Stop loss = higher of −{settings.stop_loss_pct}% (₹{f2(row.initial_sl)}) and the {settings.trail_bars}-week low
              {row.tsl != null ? ` (₹${f2(row.tsl)})` : ''}. Target = +{settings.target_pct}%.
              “If price is {p.condition}” because the live price is {p.condition === 'below' ? 'at or above' : 'below'} the entry
              {p.entryPct > 1 ? ` — it moved ${f2(p.entryPct)}% since the scan, re-check before buying` : ''}.
              {ltp != null && p.entryPct < 0.25 && ' The entry is within 0.25% of the live price: if Upstox asks for a trigger further away, keep its default 0.25% — the stop loss and target stay as shown.'}
              <div className="mt-1.5">Every Friday after 3 PM: if the new {settings.trail_bars}-week low is higher, modify this GTT’s stop loss up to it (Tool portfolio / Buy candidates show the TSL).</div>
            </div>

            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => copy(summary, 'order details')}
                className="inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-sm hover:bg-accent">
                <LuCopy className="size-4" /> Copy all details
              </button>
              <a href="https://pro.upstox.com/" target="_blank" rel="noreferrer"
                className="inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-sm hover:bg-accent">
                <LuExternalLink className="size-4" /> Open Upstox Pro
              </a>
            </div>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}
