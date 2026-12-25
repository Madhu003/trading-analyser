import { useEffect, useState } from 'react'
import { toast } from '@/lib/toast'
import { LuBan, LuCircleCheck, LuLoaderCircle, LuRefreshCw, LuTriangleAlert } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { usePlaceOrder, usePreviewOrder } from '../api/queries'
import type { OrderAction } from '@/constants'
import Info from './Info'
import { inr, num, pnlInr, tone } from '../format'

import type { ReactNode } from 'react'
import type { StockOrderPlan } from '@/types/api'

function Field({ label, children, className = '', term }: { label: ReactNode; children: ReactNode; className?: string; term?: string }) {
  return (
    <div className="rounded-lg border bg-muted/30 px-3 py-2">
      <div className="flex items-center text-xs text-muted-foreground">{label}{term && <Info term={term} />}</div>
      <div className={`font-semibold tabular-nums ${className}`}>{children}</div>
    </div>
  )
}

/**
 * Confirmation for a real Upstox order: BUY (entry + stop-loss + target in one GTT) or SELL (clear).
 * Nothing is sent until the user ticks the acknowledgement, types the symbol and presses Confirm;
 * the server also requires the one-time token from the preview.
 */
/** What to buy or sell (the dialog previews it with the server, then asks for confirmation). */
export interface OrderRequest {
  action: OrderAction
  symbol: string
  qty?: number | null
  price?: number | null
  stop_loss?: number | null
  target?: number | null
}

export default function OrderDialog({ order, onClose }: { order: OrderRequest; onClose: () => void }) {
  const [qty, setQty] = useState<number | ''>(order.qty ?? '')
  const [trail, setTrail] = useState<number | ''>('')        // '' = trail at the stop's own distance
  const [ack, setAck] = useState(false)
  const [typed, setTyped] = useState('')
  const [secondsLeft, setSecondsLeft] = useState(0)
  const preview = usePreviewOrder()
  const place = usePlaceOrder()

  const check = (q: number | '', t: number | '' = trail) => {
    setAck(false)
    setTyped('')
    preview.mutate({ ...order, qty: q === '' ? null : Number(q), trail_pct: t === '' ? null : Number(t) },
      { onSuccess: (p) => setSecondsLeft(p.expires_in || 0) })
  }
  useEffect(() => { check(qty) }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!secondsLeft) return undefined
    const t = setTimeout(() => setSecondsLeft((v) => v - 1), 1000)
    return () => clearTimeout(t)
  }, [secondsLeft])

  const pv = preview.data
  const p: Partial<StockOrderPlan> = pv?.plan || {}
  const buy = order.action === 'BUY'
  const done = place.data
  const canConfirm = pv?.confirm_token && ack && secondsLeft > 0 && !place.isPending && typed.trim().toUpperCase() === order.symbol

  const confirm = () => pv?.confirm_token && place.mutate(pv.confirm_token, {
    onSuccess: (r) => toast.success(`${buy ? 'Buy' : 'Sell'} ${order.symbol} sent to Upstox`, { description: `${r.status}${r.gtt_id ? ` · GTT ${r.gtt_id}` : ''}` }),
    onError: (e) => toast.error('Order failed', { description: e.message }),
  })

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">
            {buy ? 'Buy' : 'Sell'} {order.symbol}
            {pv?.mode === 'paper' ? <Badge variant="outline" className="border-warning/50 text-warning">Paper order · virtual money</Badge> : <><Badge variant="destructive">Real order · Upstox</Badge><Info term="live" /></>}
          </DialogTitle>
          <DialogDescription>{p.name || (pv?.mode === 'paper' ? 'Paper trading — filled with virtual money, nothing is sent to Upstox.' : 'Review every detail — this places a real order in your Upstox demat account.')}</DialogDescription>
        </DialogHeader>

        {done ? (
          <Alert>
            <LuCircleCheck className="text-success" />
            <AlertTitle>Order sent to Upstox — {done.status}</AlertTitle>
            <AlertDescription>{done.message}{done.gtt_id && <> · GTT {done.gtt_id}</>}{done.order_id && <> · order {done.order_id}</>}</AlertDescription>
          </Alert>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              <div className="col-span-2 space-y-1 sm:col-span-1">
                <Label htmlFor="qty" className="text-xs text-muted-foreground">Quantity</Label>
                <div className="flex gap-1.5">
                  <Input id="qty" type="number" min="1" value={qty} onChange={(e) => setQty(e.target.value === '' ? '' : Number(e.target.value))} className="h-8" />
                  <Button variant="outline" size="icon-sm" onClick={() => check(qty)} disabled={preview.isPending} aria-label="Re-check">
                    <LuRefreshCw className={preview.isPending ? 'animate-spin' : ''} />
                  </Button>
                </div>
              </div>
              <Field label="Price (live)" term="cmp">{inr(p.price)}</Field>
              <Field label="Order value">{inr(p.value)}</Field>
              {buy && <>
                <Field label="StopLoss" term="stop_loss" className="text-destructive">{num(p.stop_loss)}</Field>
                <Field label="Target" term="target" className="text-success">{num(p.target)}</Field>
                <Field label="Max loss" term="max_loss" className="text-destructive">{inr(p.max_loss)}</Field>
                <Field label="If target hit" term="potential_gain" className="text-success">{inr(p.potential_gain)}</Field>
                <div className="col-span-2 space-y-1 rounded-lg border bg-muted/30 px-3 py-2 sm:col-span-3">
                  <Label htmlFor="trail" className="text-xs text-muted-foreground">Trailing stop-loss % (blank = same as the stop, 0 = off)</Label>
                  <div className="flex items-center gap-1.5">
                    <Input id="trail" type="number" min="0" step="1" inputMode="decimal" value={trail} placeholder={p.trail_pct ? String(p.trail_pct) : ''}
                      onChange={(e) => setTrail(e.target.value === '' ? '' : Number(e.target.value))} className="h-8 w-24" />
                    <Button variant="outline" size="icon-sm" onClick={() => check(qty, trail)} disabled={preview.isPending} aria-label="Re-check trailing stop">
                      <LuRefreshCw className={preview.isPending ? 'animate-spin' : ''} />
                    </Button>
                    <span className="text-xs text-muted-foreground">
                      {p.trailing_gap ? `stop moves up with the price, ${inr(p.trailing_gap)} below its high (Upstox GTT)` : 'stop stays fixed'}
                    </span>
                  </div>
                </div>
              </>}
              {!buy && p.avg_price != null && <>
                <Field label="Avg buy price">{num(p.avg_price)}</Field>
                <Field label="Estimated P&L" className={tone(p.pnl_estimate)}>{pnlInr(p.pnl_estimate)}</Field>
              </>}
            </div>

            {!!pv?.steps?.length && (
              <div>
                <h3 className="mb-1 flex items-center text-sm font-medium">What will happen<Info term={buy ? 'gtt' : 'clear'} /></h3>
                <ol className="ml-5 list-decimal space-y-0.5 text-sm text-muted-foreground">{pv.steps.map((s) => <li key={s}>{s}</li>)}</ol>
              </div>
            )}

            {pv && (
              <div>
                <h3 className="mb-1 flex items-center text-sm font-medium">Guardrail checks<Info term="guardrails" /></h3>
                <ul className="space-y-1 text-sm">
                  {pv.checks.map((c) => (
                    <li key={c.check} className="flex items-start gap-2">
                      {c.ok ? <LuCircleCheck className="mt-0.5 size-4 shrink-0 text-success" aria-label="passed" />
                        : c.blocking ? <LuBan className="mt-0.5 size-4 shrink-0 text-destructive" aria-label="blocked" />
                          : <LuTriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-label="warning" />}
                      <span><span className="font-medium">{c.check}</span> <span className="text-muted-foreground">— {c.detail}</span></span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {preview.isPending && !pv && <p className="flex items-center gap-2 text-sm text-muted-foreground"><LuLoaderCircle className="animate-spin" /> Checking with Upstox…</p>}
            {(preview.error || place.error) && <Alert variant="destructive"><AlertDescription>{(preview.error || place.error)?.message}</AlertDescription></Alert>}
            {pv && !pv.blocked_by?.length && pv.checks.some((c) => !c.ok && !c.blocking) && (
              <Alert className="border-warning/50"><AlertTitle className="text-warning">Warnings</AlertTitle>
                <AlertDescription>{pv.checks.filter((c) => !c.ok && !c.blocking).map((c) => c.check).join(', ')} — over your own limits. You can still place this order.</AlertDescription></Alert>
            )}
            {!!pv?.blocked_by?.length && (
              <Alert variant="destructive"><AlertTitle>Blocked</AlertTitle><AlertDescription>{pv.blocked_by.join(', ')} — fix these to continue.</AlertDescription></Alert>
            )}

            {pv?.confirm_token && (
              <>
                <Separator />
                <div className="space-y-3">
                  <div className="flex items-start gap-2">
                    <Checkbox id="ack" checked={ack} onCheckedChange={(v) => setAck(!!v)} className="mt-0.5" />
                    <Label htmlFor="ack" className="font-normal leading-snug">
                      I reviewed the quantity, price, stop-loss and target, and understand this places {pv.mode === 'paper' ? 'a PAPER order with virtual money (nothing goes to Upstox)' : 'a REAL order with my money'}.
                    </Label>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="sym" className="text-xs text-muted-foreground">Type <strong className="text-foreground">{order.symbol}</strong> to confirm</Label>
                    <Input id="sym" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" className="h-8" />
                  </div>
                  <p className="text-xs text-muted-foreground">Confirmation expires in {Math.max(secondsLeft, 0)}s{secondsLeft <= 0 ? ' — press re-check' : ''}.</p>
                </div>
              </>
            )}
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{done ? 'Close' : 'Cancel'}</Button>
          {!done && (
            <Button variant="destructive" disabled={!canConfirm} onClick={confirm}>
              {place.isPending && <LuLoaderCircle className="animate-spin" />} Confirm {pv?.mode === 'paper' ? 'paper ' : ''}{buy ? 'buy' : 'sell'}{pv?.mode === 'paper' ? '' : ' on Upstox'}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
