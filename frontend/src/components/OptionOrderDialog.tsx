import { useEffect, useState, type ReactNode } from 'react'
import { useLivePrice } from '@/lib/live'
import LiveDot from './LiveDot'
import type { OptionOrderRequest } from '../api/queries'
import type { OptionOrderPlan } from '@/types/api'
import { LuBan, LuCircleCheck, LuLoaderCircle, LuRefreshCw, LuTriangleAlert } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'
import { useOptionOrder } from '../api/queries'
import { inr, num } from '../format'

function Field({ label, children, className }: { label: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className="rounded-lg border bg-muted/30 px-3 py-2">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={cn('font-semibold tabular-nums', className)}>{children}</div>
    </div>
  )
}

/**
 * Confirmation for an EMA order: an index option buy ({ body }), intraday shares ({ equity }) or an exit ({ exitId }).
 * The order is sent only after: the server's checks pass, you tick the box, and press the red button
 * within the confirmation window. The server also requires the one-time token from this preview.
 */
export default function OptionOrderDialog({ request, onClose }: { request: OptionOrderRequest; onClose: () => void }) {
  const { preview, place } = useOptionOrder()
  const [ack, setAck] = useState(false)
  const [left, setLeft] = useState(0)
  const exit = !!request.exitId

  const load = () => {
    setAck(false)
    preview.mutate(request, { onSuccess: (p) => setLeft(p.expires_in || 0) })
  }
  useEffect(load, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!left) return undefined
    const t = setTimeout(() => setLeft((v) => v - 1), 1000)
    return () => clearTimeout(t)
  }, [left])

  const pv = preview.data
  const p: Partial<OptionOrderPlan> = pv?.plan || {}
  const shares = p.segment === 'equity' || !!request.equity
  const paper = pv?.mode === 'paper'
  const done = place.data
  const can = pv?.confirm_token && ack && left > 0 && !place.isPending && !done
  const confirm = () => pv?.confirm_token && place.mutate(pv.confirm_token, {
    onSuccess: (r) => toast.success(`${exit ? 'Sell' : 'Buy'} ${pv.symbol} ${paper ? 'filled (paper)' : 'sent to Upstox'}`, { description: r.message }),
    onError: (e) => toast.error('Order failed', { description: e.message }),
  })

  return (
    <Dialog open onOpenChange={(o) => !o && !place.isPending && onClose()}>
      <DialogContent className="max-h-[92svh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <span className={exit ? 'text-destructive' : 'text-success'}>{exit ? 'SELL' : 'BUY'}</span>
            {pv?.symbol || (preview.isPending ? 'Checking…' : 'Option order')}
          </DialogTitle>
          <DialogDescription>
            {shares ? 'Intraday shares · ' : 'Index option · '}
            {paper ? 'PAPER order — virtual money, nothing is sent to Upstox.' : 'Real order on your Upstox account. Nothing is sent until you confirm below.'}
          </DialogDescription>
        </DialogHeader>

        {preview.isPending && <div className="flex justify-center p-6"><LuLoaderCircle className="size-6 animate-spin text-muted-foreground" /></div>}
        {preview.error && <Alert variant="destructive"><AlertTitle>Can’t prepare the order</AlertTitle><AlertDescription>{preview.error.message}</AlertDescription></Alert>}

        {pv && (
          <div className="space-y-4">
            {!exit && pv.signal && (
              <p className="text-sm text-muted-foreground">
                Signal: <b className={pv.signal.trend === 'bullish' ? 'text-success' : 'text-destructive'}>{pv.signal.trend}</b> on {p.underlying} {p.timeframe}
                {shares ? null : <>{' '}· spot {num(p.spot)} · ATM strike {num(p.atm_strike)}</>}
              </p>
            )}
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {shares ? <Field label="Quantity">{p.qty} shares</Field> : <>
                <Field label="Contract">{p.option_type} {num(p.strike)}</Field>
                <Field label="Expiry">{p.expiry}</Field>
                <Field label="Quantity">{p.lots} lot × {p.lot_size} = {p.qty}</Field>
              </>}
              <Field label="Live price"><LiveLtp instrumentKey={p.instrument_key} fallback={p.ltp} /></Field>
              <Field label={exit ? 'Limit (sell at least)' : 'Limit (pay at most)'}>{num(p.price)}</Field>
              <Field label={exit ? 'You receive about' : shares ? 'Order value' : 'Premium (total)'} className={exit ? '' : 'text-warning'}>{inr(p.value)}</Field>
              {exit ? <Field label="P&L before charges" className={(p.pnl_estimate ?? 0) >= 0 ? 'text-success' : 'text-destructive'}>{inr(p.pnl_estimate)}</Field>
                : !shares && <Field label="Most you can lose" className="text-destructive">{inr(p.max_loss)}</Field>}
              <Field label="Product">{p.product === 'I' ? 'Intraday' : 'Carry (NRML)'}</Field>
            </div>

            <ul className="list-inside list-disc space-y-1 text-sm">{pv.steps.map((s) => <li key={s}>{s}</li>)}</ul>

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

            {!!pv.blocked_by?.length && (
              <Alert variant="destructive"><AlertTitle>Can’t place this order</AlertTitle>
                <AlertDescription>Blocked by: {pv.blocked_by.join(', ')}</AlertDescription></Alert>
            )}
            {done && (
              <Alert><AlertTitle>{paper ? 'Filled with virtual money' : 'Sent to Upstox'}</AlertTitle>
                <AlertDescription>{done.message} · order {done.order_id}. Track it in the Order tracker.</AlertDescription></Alert>
            )}
            {pv.confirm_token && !done && (
              <label className="flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm">
                <Checkbox checked={ack} onCheckedChange={(v) => setAck(!!v)} className="mt-0.5" />
                <span>I understand this places a <b>{pv.mode === 'paper' ? 'paper (virtual money)' : 'real'} {exit ? 'sell' : 'buy'} order</b> for {p.qty} {pv.symbol}
                  {exit || shares ? '' : <> and I can lose the whole premium of <b>{inr(p.value)}</b></>}.</span>
              </label>
            )}
          </div>
        )}

        <DialogFooter className="gap-2">
          {pv && !done && (left > 0
            ? <span className="mr-auto self-center text-xs text-muted-foreground">confirm within {left}s</span>
            : pv.confirm_token && <Button variant="ghost" size="sm" className="mr-auto" onClick={load}><LuRefreshCw /> Check again</Button>)}
          <Button variant="outline" onClick={onClose} disabled={place.isPending}>{done ? 'Close' : 'Cancel'}</Button>
          {!done && (
            <Button variant="destructive" onClick={confirm} disabled={!can}>
              {place.isPending && <LuLoaderCircle className="animate-spin" />} Place {pv?.mode === 'paper' ? 'paper' : 'real'} {exit ? 'sell' : 'buy'} order
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** The contract's price, streaming live from Upstox (else the price from the preview). */
function LiveLtp({ instrumentKey, fallback }: { instrumentKey?: string | null; fallback?: number | null }) {
  const q = useLivePrice({ key: instrumentKey })
  return <>{num(q?.ltp ?? fallback)}{q && <LiveDot />}</>
}
